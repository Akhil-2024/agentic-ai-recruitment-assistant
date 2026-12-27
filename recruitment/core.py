"""Durable workflow, retrieval, document processing and tool orchestration."""
from __future__ import annotations
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
def now(): return datetime.now(UTC)
def stamp(): return now().isoformat()
def uid(): return uuid.uuid4().hex
def dump(value): return json.dumps(value, ensure_ascii=False)
def load(value): return json.loads(value)
def clean(value, limit=15000):
    return str(value or "").strip()[:limit]
def parse_time(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None: raise ValueError()
        return dt.astimezone(UTC)
    except (ValueError, AttributeError):
        raise ValueError("Use an ISO 8601 date and time with a timezone.")
def require(value, message):
    if not value: raise ValueError(message)

class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS objects (
              kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,
              updated TEXT NOT NULL, PRIMARY KEY(kind,id));
            CREATE TABLE IF NOT EXISTS audit (
              seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
              event TEXT NOT NULL, object_id TEXT NOT NULL, details TEXT NOT NULL);
            """)
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db
    def put(self, kind, obj):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO objects VALUES(?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data,updated=excluded.updated", (kind,obj["id"],dump(obj),stamp()))
        return obj
    def get(self, kind, ident):
        with self.lock, self.connect() as db:
            row=db.execute("SELECT data FROM objects WHERE kind=? AND id=?",(kind,ident)).fetchone()
        if row is None: raise ValueError(f"{kind} not found.")
        return load(row["data"])
    def all(self, kind):
        with self.lock, self.connect() as db:
            return [load(x["data"]) for x in db.execute("SELECT data FROM objects WHERE kind=? ORDER BY updated,id",(kind,))]
    def delete(self,kind,ident):
        with self.lock, self.connect() as db: db.execute("DELETE FROM objects WHERE kind=? AND id=?",(kind,ident))
    def audit(self,event,ident,details=None):
        with self.lock,self.connect() as db:
            db.execute("INSERT INTO audit(at,event,object_id,details) VALUES(?,?,?,?)",(stamp(),event,ident,dump(details or {})))
    def events(self,limit=100):
        with self.lock,self.connect() as db:
            return [dict(x)|{"details":load(x["details"])} for x in db.execute("SELECT * FROM audit ORDER BY seq DESC LIMIT ?",(limit,))]

def document_text(filename, data):
    if len(data)>5_000_000: raise ValueError("File exceeds 5 MB.")
    suffix=Path(filename).suffix.lower()
    try:
        if suffix==".pdf":
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(data))
            if reader.is_encrypted: raise ValueError("Encrypted PDF is unsupported.")
            if len(reader.pages)>40: raise ValueError("Maximum 40 PDF pages.")
            text="\n".join(p.extract_text() or "" for p in reader.pages)
        elif suffix==".docx":
            from docx import Document
            d=Document(io.BytesIO(data)); text="\n".join([p.text for p in d.paragraphs]+[" ".join(c.text for c in row.cells) for t in d.tables for row in t.rows])
        elif suffix in {".txt",".md"}: text=data.decode("utf-8")
        else: raise ValueError("Use PDF, DOCX, TXT or MD.")
    except ValueError: raise
    except Exception: raise ValueError("Could not parse document; try a text-exported PDF or TXT.")
    text=clean(text,60000)
    require(text,"No extractable text; scanned files require OCR before upload.")
    return text

def words(text): return re.findall(r"[a-z0-9][a-z0-9+#.-]*",text.lower())
STOP={"a","the","i","to","we","for","and","of","in","want","hire","with","on","is","our","looking","need","an"}
def retrieve(docs,query,k=4):
    """Transparent lexical RAG. Each result includes a source ID and chunk number."""
    terms=set(words(query))-STOP
    hits=[]
    for doc in docs:
        text=doc["text"]
        for index,start in enumerate(range(0,len(text),700)):
            chunk=text[max(0,start-80):start+700]
            tokens=words(chunk)
            score=sum(min(tokens.count(t),3) for t in terms)
            if score: hits.append({"source_id":doc["id"],"source":doc["title"],"chunk":index+1,"excerpt":chunk,"score":score})
    return sorted(hits,key=lambda h:(-h["score"],h["source_id"],h["chunk"]))[:k]

DEFAULT_SKILLS=["Python","REST API","SQL","Git"]
def normalize_role(message):
    text=re.sub(r"^\s*(?:i\s+)?(?:want\s+to\s+|would\s+like\s+to\s+|need\s+to\s+)?(?:hire|recruit|find|create\s+(?:a\s+)?(?:jd|job)\s+for)\s+","",message,flags=re.I).strip()
    text=re.sub(r"^(?:a|an)\s+","",text,flags=re.I)
    text=re.sub(r"\bback[ -]?end\b","Backend",text,flags=re.I)
    return (text.rstrip(".?!") or "New role")[:120].title()

def evidence_for(text,criteria):
    """Extract auditable exact-match evidence, not a score, recommendation or inference."""
    result=[]
    for skill in criteria:
        pattern=r"(?<![\w])"+re.escape(skill)+r"(?![\w])"
        lines=[]
        for line in text.splitlines():
            if re.search(pattern,line,re.I):
                # Limit displayed evidence to the matching job-related phrase. Avoid incidental PII.
                m=re.search(pattern,line,re.I)
                lines.append(m.group(0))
                if len(lines)>=3: break
        result.append({"criterion":skill,"evidence":lines,"status":"mentioned" if lines else "not evidenced"})
    return result

class Engine:
    def __init__(self,store,tools):
        self.s=store;self.tools=tools;self.lock=threading.RLock()
        # Recover interrupted local executions without guessing the provider outcome.
        for action in self.s.all("actions"):
            if action["status"]=="executing":
                action["status"]="failed";action["error"]="Interrupted execution. Verify external receipts before retrying."
                self.s.put("actions",action)
    def add_doc(self,title,text,kind="policy"):
        require(kind in {"policy","jd","questions","offer","onboarding"},"Unknown document category.")
        require(clean(title,120) and clean(text),"Title and text are required.")
        obj={"id":uid(),"title":clean(title,120),"kind":kind,"text":clean(text,60000),"created":stamp()}
        self.s.put("docs",obj);self.s.audit("document.added",obj["id"],{"category":kind});return obj
    def jobs(self): return self.s.all("jobs")
    def applicants(self,job_id): return [c for c in self.s.all("applicants") if c["job_id"]==job_id]
    def actions(self,job_id=None): return [a for a in self.s.all("actions") if job_id is None or a["job_id"]==job_id]
    def draft(self,role,criteria=None,location="",employment="Full-time",goal=8):
        require(clean(role,120),"Role is required.")
        role=clean(role,120)
        refs=retrieve([d for d in self.s.all("docs") if d["kind"] in {"jd","policy"}],role)
        if criteria is None:
            # Prior JD examples can inform a draft; recruiter must edit/approve criteria before publication.
            found=[]
            for r in refs:
                for line in r["excerpt"].splitlines():
                    if re.match(r"\s*(?:Required skills|Skills):",line,re.I):
                        found.extend(x.strip() for x in line.split(":",1)[1].split(",") if x.strip())
            criteria=list(dict.fromkeys(found))[:10]
            if not criteria and re.search(r"backend|software|developer",role,re.I): criteria=DEFAULT_SKILLS.copy()
        criteria=self.criteria(criteria or [])
        desc=self.template(role,criteria,location,employment,refs)
        try:
            llm=self.tools.draft_jd(role,criteria,location,employment,refs)
            if llm: desc=llm
        except Exception:
            llm=None
        job={"id":uid(),"role":role,"location":clean(location,120),"employment":clean(employment,60),"criteria":criteria,
             "draft":desc,"sources":refs,"version":1,"status":"draft","posted_at":None,"goal":max(1,min(int(goal),10000)),
             "created":stamp(),"channels":[],"draft_method":"llm_with_retrieval" if llm else "retrieval_template",
             "history":[]}
        self.s.put("jobs",job);self.s.audit("job.drafted",job["id"],{"version":1,"source_ids":[r["source_id"] for r in refs]});return job
    @staticmethod
    def criteria(items):
        require(isinstance(items,list),"Criteria must be a list.")
        output=[]
        for s in items:
            s=clean(s,60)
            if s and s not in output: output.append(s)
        require(len(output)<=20,"At most 20 job-related criteria.")
        # This is a basic guard, not a complete discrimination/compliance classifier.
        prohibited=r"\b(age|gender|sex|male|female|religion|caste|race|ethnicity|nationality|disability|marital|pregnan\w*|birth|photo|appearance|citizenship|surname)\b"
        require(not any(re.search(prohibited,x,re.I) for x in output),"Use only job-related, observable skills; demographic criteria are not supported.")
        return output
    @staticmethod
    def template(role,criteria,location,employment,refs):
        skills="\n".join("- "+x for x in criteria) or "- Confirm role-specific skills with the hiring manager."
        return (f"{role}\n\nLocation: {location or 'To be confirmed'}\nEmployment: {employment}\n\n"
                f"About the role\nJoin the team to deliver reliable, maintainable work as a {role}.\n\n"
                f"Responsibilities\n- Deliver and maintain role-related solutions.\n- Collaborate with the team, document decisions, and improve quality.\n\n"
                f"Job-related skills (confirm before publication)\n{skills}\n\n"
                "Selection process\nRecruiter review followed by a structured interview. Candidates may request reasonable accommodations through the recruiter.\n"
                "Company-specific compensation, benefits, and working arrangements must be confirmed by the recruiter.")
    def revise(self,job_id,draft,criteria,location=None):
        with self.lock:
            job=self.s.get("jobs",job_id)
            require(clean(draft),"JD cannot be empty.")
            job["history"].append({"version":job["version"],"draft":job["draft"],"criteria":job["criteria"],"at":stamp()})
            job["version"]+=1;job["draft"]=clean(draft,20000);job["criteria"]=self.criteria(criteria)
            if location is not None: job["location"]=clean(location,120)
            job["status"]="revision_draft" if job["posted_at"] else "draft"
            self.s.put("jobs",job)
            for c in self.applicants(job_id):
                c["evidence"]=evidence_for(c["resume"],job["criteria"]);c["criteria_version"]=job["version"]
                self.s.put("applicants",c)
            self.s.audit("job.revised",job_id,{"version":job["version"]});return job
    def propose(self,job_id,kind,payload):
        with self.lock:
            job=self.s.get("jobs",job_id)
            require(kind in {"publish","interview","offer","onboarding","intro"},"Unsupported action.")
            payload=dict(payload)
            if kind=="publish":
                channels=payload.get("channels",[])
                require(isinstance(channels,list) and channels and set(channels)<= {"linkedin","naukri","manual"},"Choose approved posting channels.")
                require(job["criteria"],"Confirm at least one job-related criterion.")
                payload={"channels":list(dict.fromkeys(channels)),"version":job["version"],"draft":job["draft"],"role":job["role"],"location":job["location"],"employment":job["employment"],"operation":"update" if job["posted_at"] else "create"}
            else:
                candidate=self.s.get("applicants",payload.get("candidate_id",""))
                require(candidate["job_id"]==job_id,"Applicant belongs to another job.")
                require(candidate["stage"] in {"shortlisted","interview_scheduled","interviewed","selected","offer_sent","accepted","onboarding"},"A recruiter must shortlist this candidate first.")
                if kind=="interview":
                    require(candidate["stage"]=="shortlisted","Candidate must be human-shortlisted and not already scheduled.")
                    require(candidate.get("availability_confirmed") is True,"Confirm the candidate's availability/consent first.")
                    start=parse_time(payload.get("start",""));end=parse_time(payload.get("end",""))
                    require(start>now() and end>start and end-start<=timedelta(hours=4),"Choose a future slot of at most four hours.")
                    interviewer=clean(payload.get("interviewer"),160);require(interviewer,"Interviewer email is required.")
                    payload={"candidate_id":candidate["id"],"start":start.isoformat(),"end":end.isoformat(),"interviewer":interviewer}
                elif kind=="offer":
                    require(candidate["stage"]=="selected","Human selection is required before drafting an offer.")
                    terms=clean(payload.get("terms"),5000);require(terms,"Enter approved compensation, start date and offer terms.")
                    payload={"candidate_id":candidate["id"],"terms":terms,"body":f"Hello {candidate['name']},\n\nWe are pleased to extend an offer for {job['role']}, subject to the approved terms below.\n\n{terms}\n\nPlease contact the recruiter to confirm acceptance.\n\nRecruiting Team"}
                elif kind=="onboarding":
                    require(candidate["stage"]=="accepted","Record actual offer acceptance before onboarding.")
                    payload={"candidate_id":candidate["id"],"tasks":["Welcome email","HR record request","IT access request (least privilege review)","Laptop provisioning request"]}
                else:
                    require(candidate["stage"] in {"accepted","onboarding"},"Intro meetings require accepted offer.")
                    start=parse_time(payload.get("start",""));end=parse_time(payload.get("end",""))
                    require(start>now() and end>start and end-start<=timedelta(hours=4),"Choose future start/end.")
                    payload={"candidate_id":candidate["id"],"start":start.isoformat(),"end":end.isoformat(),"interviewer":clean(payload.get("interviewer"),160)}
                    require(payload["interviewer"],"Meeting host email required.")
            # Return same pending action on repeated intent.
            for item in self.actions(job_id):
                if item["kind"]==kind and item["payload"]==payload and item["status"] in {"pending","executing","succeeded","failed"}: return item
            a={"id":uid(),"job_id":job_id,"kind":kind,"payload":payload,"status":"pending","created":stamp(),"receipts":[]}
            self.s.put("actions",a);self.s.audit("action.proposed",a["id"],{"kind":kind,"job_id":job_id});return a
    def add_applicant(self,job_id,name,email,resume,source="manual",external_id=None):
        with self.lock:
            job=self.s.get("jobs",job_id)
            require(job["posted_at"],"Publish the job first.")
            require(clean(name,120) and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email or ""), "Name and valid email required.")
            require(clean(resume),"Résumé is empty.")
            for c in self.applicants(job_id):
                if c["email"].casefold()==email.casefold() or (external_id and c.get("external_id")==external_id and c.get("source")==source): return c
            c={"id":uid(),"job_id":job_id,"name":clean(name,120),"email":clean(email,180),"resume":clean(resume,60000),
               "source":clean(source,60),"external_id":clean(external_id,160),"stage":"review",
               "evidence":evidence_for(resume,job["criteria"]),"criteria_version":job["version"],"created":stamp(),
               "availability_confirmed":False,"decisions":[]}
            self.s.put("applicants",c);self.s.audit("applicant.received",c["id"],{"job_id":job_id,"source":source});return c
    def decision(self,cid,stage,note,availability=False):
        with self.lock:
            c=self.s.get("applicants",cid)
            allowed={"review":{"shortlisted","not_selected"},"shortlisted":{"shortlisted","review","not_selected"},
                     "interview_scheduled":{"interviewed","not_selected"},"interviewed":{"selected","not_selected"},
                     "selected":{"interviewed"},"offer_sent":{"accepted","declined"}}
            require(stage in allowed.get(c["stage"],set()),"Invalid transition; follow the human review and interview stages.")
            require(clean(note,1000),"Record a recruiter decision/verification note.")
            c["stage"]=stage;c["availability_confirmed"]=bool(availability) if stage=="shortlisted" else c["availability_confirmed"]
            c["decisions"].append({"stage":stage,"note":clean(note,1000),"at":stamp(),"actor":"recruiter"})
            self.s.put("applicants",c);self.s.audit("applicant.human_decision",cid,{"stage":stage});return c
    def _tool_step(self,a,name,operation,payload):
        for r in a["receipts"]:
            if r["step"]==name and r["status"]=="ok": return r
        key=f"{a['id']}:{name}"
        r=self.tools.execute(operation,payload,key)
        result={"step":name,"status":"ok","provider":r.get("provider",operation),"mode":r["mode"],"external_id":r.get("external_id"),"detail":r.get("detail","")}
        a["receipts"].append(result)
        self.s.put("actions",a);self.s.audit("tool.completed",a["id"],{"step":name,"mode":result["mode"]});return result
    def resolve(self,aid,approve):
        with self.lock:
            a=self.s.get("actions",aid)
            if a["status"]=="succeeded": return a
            require(a["status"] in {"pending","failed"},"Action is no longer awaiting approval.")
            if not approve:
                require(not a["receipts"],"Cannot reject an action with completed tool steps; review and reconcile.")
                a["status"]="rejected";self.s.put("actions",a);self.s.audit("action.rejected",aid);return a
            job=self.s.get("jobs",a["job_id"]);p=a["payload"];kind=a["kind"]
            if kind=="publish": require(p["version"]==job["version"],"JD changed. Create a new publishing approval.")
            else:
                c=self.s.get("applicants",p["candidate_id"])
                stages={"interview":{"shortlisted"},"offer":{"selected"},"onboarding":{"accepted"},"intro":{"accepted","onboarding"}}
                require(c["stage"] in stages[kind],"Candidate stage changed; create a new approval.")
                if kind=="interview": require(c["availability_confirmed"],"Candidate availability has not been confirmed.")
            a["status"]="executing";a["approved_at"]=stamp();a.pop("error",None)
            self.s.put("actions",a);self.s.audit("action.approved",aid,{"kind":kind})
            try:
                if kind=="publish":
                    for channel in p["channels"]:
                        self._tool_step(a,"publish_"+channel,"posting:"+channel,p|{"job_id":job["id"]})
                    manual_only=all(r["mode"]=="manual" for r in a["receipts"])
                    job["status"]="manual_ready" if manual_only else "posted"
                    if not manual_only: job["posted_at"]=job["posted_at"] or stamp()
                    job["channels"]=list(dict.fromkeys(job["channels"]+p["channels"]))
                    if not manual_only: job["published_version"]=job["version"]
                    self.s.put("jobs",job)
                elif kind in {"interview","intro"}:
                    require(parse_time(p["start"])>now(),"The proposed meeting is now in the past.")
                    for o in self.s.all("meetings"):
                        if o["action_id"]!=aid and (o["interviewer"].casefold()==p["interviewer"].casefold() or o["candidate_id"]==c["id"]) and parse_time(o["start"])<parse_time(p["end"]) and parse_time(p["start"])<parse_time(o["end"]):
                            raise ValueError("Calendar conflict. Propose a different time.")
                    calendar=self._tool_step(a,"calendar","calendar",p|{"email":c["email"],"role":job["role"],"kind":kind})
                    self.s.put("meetings",{"id":aid,"action_id":aid,"job_id":job["id"],"candidate_id":c["id"],"kind":kind,"start":p["start"],"end":p["end"],"interviewer":p["interviewer"],"receipt":calendar})
                    self._tool_step(a,"mail","mail",{"to":c["email"],"subject":f"{kind.title()} - {job['role']}","body":f"Hello {c['name']},\nYour meeting is scheduled for {p['start']} to {p['end']} (UTC). Host: {p['interviewer']}. Contact the recruiter if you need to reschedule."})
                    if kind=="interview":
                        c["stage"]="interview_scheduled";self.s.put("applicants",c)
                elif kind=="offer":
                    self._tool_step(a,"offer_mail","mail",{"to":c["email"],"subject":f"Offer - {job['role']}","body":p["body"]})
                    c["stage"]="offer_sent";self.s.put("applicants",c)
                elif kind=="onboarding":
                    self._tool_step(a,"hr_request","hrms",{"candidate_id":c["id"],"name":c["name"],"email":c["email"],"role":job["role"],"tasks":p["tasks"][1:]})
                    self._tool_step(a,"welcome_mail","mail",{"to":c["email"],"subject":"Welcome - onboarding next steps","body":"Welcome! Our HR and IT teams will review the onboarding requests. Your recruiter will confirm next steps."})
                    c["stage"]="onboarding";self.s.put("applicants",c)
                a["status"]="succeeded";a["completed_at"]=stamp()
            except Exception as e:
                a["status"]="failed";a["error"]=clean(str(e),500)
            self.s.put("actions",a);self.s.audit("action."+a["status"],aid,{"kind":kind});return a
    def monitor(self,age_hours=24):
        with self.lock:
            alerts=[]
            for j in self.jobs():
                if not j["posted_at"]: continue
                count=len(self.applicants(j["id"]))
                if now()-parse_time(j["posted_at"])>=timedelta(hours=age_hours) and count<j["goal"]:
                    alerts.append(self.alert(j["id"],f"low:{j['version']}","Low application volume",f"{count} applications against goal {j['goal']}. Review job language, confirm which skills are genuinely necessary, and consider an additional authorized channel. No changes or spending without approval."))
                pending=[c for c in self.applicants(j["id"]) if c["stage"]=="review"]
                if pending: alerts.append(self.alert(j["id"],"reviews:"+str(len(pending)),"Applications awaiting review",f"{len(pending)} applicants have job-related evidence checklists ready for human review."))
                for c in self.applicants(j["id"]):
                    if c["stage"]=="offer_sent": alerts.append(self.alert(j["id"],"offer:"+c["id"],"Offer response pending","Recruiter should verify the candidate's response; no automatic acceptance."))
            for m in self.s.all("meetings"):
                if now()<=parse_time(m["start"])<=now()+timedelta(hours=24):
                    alerts.append(self.alert(m["job_id"],"meeting:"+m["id"],"Upcoming meeting",f"Meeting starts at {m['start']} UTC. Review the role's interview question bank."))
            return alerts
    def alert(self,job_id,key,title,message):
        ident=hashlib.sha256((job_id+key).encode()).hexdigest()[:32]
        try: return self.s.get("alerts",ident)
        except ValueError:
            return self.s.put("alerts",{"id":ident,"job_id":job_id,"title":title,"message":message,"created":stamp(),"read":False})
    def questions(self,job_id):
        j=self.s.get("jobs",job_id)
        refs=retrieve([d for d in self.s.all("docs") if d["kind"]=="questions"],j["role"]+" "+" ".join(j["criteria"]),4)
        return {"sources":refs,"questions":[f"Describe a concrete project where you used {x}. Explain your approach, tradeoffs, and how you verified the result." for x in j["criteria"]] +
        ["Describe how you debug a difficult problem and communicate your findings.","What would you improve in a recent relevant project?"]}
    def chat(self,job_id,message):
        text=clean(message,2000);require(text,"Enter a message.")
        lowered=text.lower()
        if re.search(r"\b(hire|recruit|create (?:a )?(?:jd|job) for)\b",lowered) and not any(x in lowered for x in ["status","how many","shortlist","offer","onboard"]):
            j=self.draft(normalize_role(text));job_id=j["id"];reply=f"Drafted {j['role']} using {len(j['sources'])} retrieved company-document passages. Review the JD and confirm job-related criteria, location and channels before requesting publication."
        elif job_id:
            j=self.s.get("jobs",job_id);cs=self.applicants(job_id)
            if any(x in lowered for x in ["monitor","low application","status","progress"]):
                self.monitor();reply=f"{j['role']}: {j['status']}; {len(cs)} applications; {sum(c['stage']=='review' for c in cs)} awaiting recruiter review. Check alerts for follow-up actions."
            elif any(x in lowered for x in ["questions","interview prep"]):
                q=self.questions(job_id);reply="Structured interview questions:\n"+"\n".join("- "+x for x in q["questions"])+"\nSee source passages in Interview Prep."
            elif any(x in lowered for x in ["publish","post job","linkedin","naukri"]):
                channels=[x for x in ("linkedin","naukri","manual") if x in lowered]
                if channels:
                    a=self.propose(job_id,"publish",{"channels":channels})
                    reply=f"Created a {a['status']} posting proposal for {', '.join(channels)} (JD v{j['version']}). Review the exact action in Approvals. No posting occurs until approval."
                else:
                    reply="For this role, consider LinkedIn for professional networks and Naukri for Indian job-seeker reach. Choose channels in the job panel or say 'post to LinkedIn and Naukri'. I will create a reviewable proposal."
            elif any(x in lowered for x in ["screen","shortlist","candidate"]) and not any(x in lowered for x in ["schedule","offer","onboard"]):
                reply=f"{len(cs)} applications are available. I extracted job-related evidence without scoring or ranking; review each checklist and manually choose the shortlist."
            elif "offer" in lowered: reply="Select a candidate after the interview, provide the approved terms and request an offer draft. Review the exact text before sending."
            elif "onboard" in lowered: reply="After a recruiter verifies offer acceptance, request onboarding. Review and approve HR/IT requests and the welcome email."
            elif "schedule" in lowered: reply="Choose a human-shortlisted applicant, confirm availability, and enter a future interview slot. I will check the calendar and execute only after approval."
            elif "revis" in lowered:
                self.monitor(0 if self.tools.mode=="demo" else 24)
                reply=f"Revision suggestion for {j['role']}: make responsibilities concrete, distinguish essential skills ({', '.join(j['criteria']) or 'not yet confirmed'}) from optional skills, clarify location and selection process. Review the JD, save a new version and request a fresh publication approval. I won't change requirements automatically."
            else: reply=f"I remember this {j['role']} search. Ask about status, posting, screening, interview questions, scheduling, revising the JD, offers or onboarding. Use action cards for exact approval."
        else: reply="Tell me what role you want to hire for, such as 'I want to hire a backend engineer'."
        entry={"id":uid(),"job_id":job_id,"user":text,"assistant":reply,"at":stamp()};self.s.put("chat",entry)
        return {"reply":reply,"job_id":job_id}
