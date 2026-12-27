import os
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch
from fastapi.testclient import TestClient
from recruitment.core import Store,Engine,now,document_text,evidence_for
from recruitment.tools import Toolbox
from recruitment.api import create_app
from recruitment.seed import seed_docs,seed_applicants

class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=self.tmp.name+"/db.sqlite"
        self.store=Store(self.path);self.engine=Engine(self.store,Toolbox(self.store,"demo"))
        seed_docs(self.engine)
        self.job=self.engine.draft("Backend Engineer")
    def tearDown(self): self.tmp.cleanup()
    def publish(self):
        a=self.engine.propose(self.job["id"],"publish",{"channels":["linkedin","naukri"]})
        self.assertEqual(a["status"],"pending")
        self.assertEqual(len(self.store.all("tool_receipts")),0)
        return self.engine.resolve(a["id"],True)
    def candidate(self):
        self.publish(); return seed_applicants(self.engine,self.job["id"])[0]
    def test_retrieval(self):
        self.assertIn("Python",self.job["criteria"])
        self.assertTrue(self.job["sources"])
        self.assertEqual(self.job["draft_method"],"retrieval_template")
    def test_publish_and_idempotency(self):
        a=self.publish()
        self.assertEqual(a["status"],"succeeded")
        self.assertEqual(len(a["receipts"]),2)
        self.assertEqual(self.engine.resolve(a["id"],True),a)
        self.assertEqual(len(self.store.all("tool_receipts")),2)
    def test_stale_jd_approval(self):
        a=self.engine.propose(self.job["id"],"publish",{"channels":["linkedin"]})
        self.engine.revise(self.job["id"],"New description",["Python"])
        with self.assertRaisesRegex(ValueError,"JD changed"): self.engine.resolve(a["id"],True)
    def test_reject(self):
        a=self.engine.propose(self.job["id"],"publish",{"channels":["manual"]})
        self.assertEqual(self.engine.resolve(a["id"],False)["status"],"rejected")
        self.assertEqual(len(self.store.all("tool_receipts")),0)
    def test_memory_chat(self):
        r=self.engine.chat(None,"I want to hire a backend engineer")
        r2=self.engine.chat(r["job_id"],"post to LinkedIn and Naukri")
        self.assertIn("proposal",r2["reply"])
        reopened=Engine(Store(self.path),Toolbox(Store(self.path),"demo"))
        self.assertEqual(len(reopened.s.all("chat")),2)
        self.assertEqual(reopened.actions(r["job_id"])[0]["status"],"pending")
    def test_evidence_human_control(self):
        c=self.candidate()
        self.assertEqual(c["stage"],"review")
        self.assertNotIn("score",c)
        self.assertEqual(c["evidence"][0]["status"],"mentioned")
        with self.assertRaises(ValueError): self.engine.propose(self.job["id"],"offer",{"candidate_id":c["id"],"terms":"Terms"})
        self.assertEqual(self.engine.add_applicant(self.job["id"],c["name"],c["email"],c["resume"])["id"],c["id"])
    def test_criteria_guard(self):
        with self.assertRaises(ValueError): self.engine.draft("Engineer",["age"])
    def test_schedule_offer_onboarding(self):
        c=self.candidate();cid=c["id"]
        self.engine.decision(cid,"shortlisted","Reviewed resume and confirmed availability",True)
        start=now()+timedelta(hours=4);end=start+timedelta(minutes=45)
        a=self.engine.propose(self.job["id"],"interview",{"candidate_id":cid,"start":start.isoformat(),"end":end.isoformat(),"interviewer":"host@example.test"})
        self.assertEqual(self.engine.resolve(a["id"],True)["status"],"succeeded")
        self.assertEqual(self.store.get("applicants",cid)["stage"],"interview_scheduled")
        self.engine.decision(cid,"interviewed","Completed interview")
        self.engine.decision(cid,"selected","Recruiter selected after interview")
        offer=self.engine.propose(self.job["id"],"offer",{"candidate_id":cid,"terms":"Fictional annual salary and start date: 1 February"})
        self.assertEqual(self.engine.resolve(offer["id"],True)["status"],"succeeded")
        with self.assertRaises(ValueError): self.engine.propose(self.job["id"],"onboarding",{"candidate_id":cid})
        self.engine.decision(cid,"accepted","Verified candidate acceptance")
        onboard=self.engine.propose(self.job["id"],"onboarding",{"candidate_id":cid})
        self.assertEqual(self.engine.resolve(onboard["id"],True)["status"],"succeeded")
        self.assertEqual(self.store.get("applicants",cid)["stage"],"onboarding")
        self.assertTrue(self.engine.questions(self.job["id"])["sources"])
    def test_calendar_conflict(self):
        c=self.candidate();d=seed_applicants(self.engine,self.job["id"])[1]
        for item in [c,d]: self.engine.decision(item["id"],"shortlisted","Availability confirmed",True)
        start=now()+timedelta(hours=2)
        p={"start":start.isoformat(),"end":(start+timedelta(hours=1)).isoformat(),"interviewer":"host@example.test"}
        a=self.engine.propose(self.job["id"],"interview",p|{"candidate_id":c["id"]})
        b=self.engine.propose(self.job["id"],"interview",p|{"candidate_id":d["id"]})
        self.assertEqual(self.engine.resolve(a["id"],True)["status"],"succeeded")
        self.assertEqual(self.engine.resolve(b["id"],True)["status"],"failed")
    def test_monitor_dedup(self):
        self.candidate()
        self.assertTrue(self.engine.monitor(0))
        initial=len(self.store.all("alerts"))
        self.engine.monitor(0)
        self.assertEqual(initial,len(self.store.all("alerts")))
    def test_live_fails_closed(self):
        engine=Engine(self.store,Toolbox(self.store,"live"))
        a=engine.propose(self.job["id"],"publish",{"channels":["linkedin"]})
        with patch.dict(os.environ,{"LINKEDIN_BRIDGE_URL":"","LINKEDIN_BRIDGE_TOKEN":""}):
            result=engine.resolve(a["id"],True)
        self.assertEqual(result["status"],"failed")
        self.assertFalse(self.store.get("jobs",self.job["id"])["posted_at"])
    def test_document_parse(self):
        self.assertEqual(document_text("cv.txt",b"Python and SQL"),"Python and SQL")
        with self.assertRaises(ValueError): document_text("bad.exe",b"hello")
        self.assertEqual(evidence_for("SQL",["Python"])[0]["status"],"not evidenced")
    def test_api(self):
        with TestClient(create_app(self.tmp.name+"/api.db","demo",False)) as client:
            self.assertEqual(client.get("/").status_code,200)
            self.assertEqual(client.get("/health").json()["mode"],"demo")
            self.assertEqual(client.post("/api/demo/documents").status_code,200)
            j=client.post("/api/chat",json={"message":"I want to hire a backend engineer"}).json()["job_id"]
            a=client.post("/api/jobs/"+j+"/actions",json={"kind":"publish","payload":{"channels":["linkedin"]}}).json()
            self.assertEqual(client.post("/api/actions/"+a["id"]+"/resolve",json={"approve":True}).json()["status"],"succeeded")
            res=client.post("/api/applications/upload",data={"job_id":j,"name":"Fictional","email":"person@example.test"},files={"file":("cv.txt",b"Python SQL","text/plain")})
            self.assertEqual(res.status_code,200)
            self.assertNotIn("resume",client.get("/api/state").json()["applicants"][0])
            self.assertEqual(client.post("/webhooks/applications",json={"job_id":j,"name":"a","email":"a@example.test","resume":"SQL"}).status_code,401)
    def test_auth(self):
        with patch.dict(os.environ,{"APP_API_KEY":"test-only"}):
            with TestClient(create_app(self.tmp.name+"/auth.db","demo",False)) as c:
                self.assertEqual(c.get("/api/state").status_code,401)
                self.assertEqual(c.get("/api/state",headers={"Authorization":"Bearer test-only"}).status_code,200)
if __name__=="__main__": unittest.main()
