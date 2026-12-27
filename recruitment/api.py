"""FastAPI HTTP and dashboard entry point."""
import asyncio
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Depends, Header, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .core import Store, Engine, document_text
from .tools import Toolbox
from .seed import seed_docs, seed_applicants

WEB=Path(__file__).resolve().parent.parent/"web"

class Doc(BaseModel):
    title:str; text:str; kind:str="policy"
class Job(BaseModel):
    role:str; criteria:list[str]|None=None; location:str=""; employment:str="Full-time"; goal:int=8
class Revision(BaseModel):
    draft:str; criteria:list[str]; location:str|None=None
class Chat(BaseModel):
    message:str; job_id:str|None=None
class Proposal(BaseModel):
    kind:str; payload:dict[str,Any]=Field(default_factory=dict)
class Approval(BaseModel):
    approve:bool
class Application(BaseModel):
    job_id:str; name:str; email:str; resume:str; source:str="manual"; external_id:str|None=None
class Decision(BaseModel):
    stage:str; note:str; availability:bool=False

def create_app(path=None,mode=None,monitor=True):
    store=Store(path or os.getenv("DATABASE_PATH","data/recruitment.db"))
    toolbox=Toolbox(store,mode); engine=Engine(store,toolbox)
    key=os.getenv("APP_API_KEY","")
    webhook_secret=os.getenv("WEBHOOK_SECRET","")
    if toolbox.mode=="live" and not key: raise RuntimeError("APP_API_KEY required for live mode.")
    def auth(authorization:str|None=Header(None)):
        if key and not secrets.compare_digest(authorization or "","Bearer "+key):
            raise HTTPException(401,"Valid recruiter API key required.")
    @asynccontextmanager
    async def lifespan(app):
        async def watch():
            while True:
                try: await asyncio.to_thread(engine.monitor)
                except Exception: pass
                await asyncio.sleep(60)
        task=asyncio.create_task(watch()) if monitor else None
        try: yield
        finally:
            if task: task.cancel()
    app=FastAPI(title="Agentic Recruitment Assistant",version="1.0.0",lifespan=lifespan)
    app.state.engine=engine
    app.mount("/static",StaticFiles(directory=WEB),name="static")
    @app.exception_handler(ValueError)
    async def invalid(request,exc):
        return JSONResponse(status_code=400,content={"detail":str(exc)})
    @app.get("/")
    def home(): return FileResponse(WEB/"index.html")
    @app.get("/health")
    def health(): return {"status":"ok","mode":toolbox.mode}
    authed=[Depends(auth)]
    @app.get("/api/state",dependencies=authed)
    def state():
        return {"mode":toolbox.mode,"jobs":engine.jobs(),
                "docs":[{k:v for k,v in d.items() if k!="text"} for d in store.all("docs")],
                "applicants":[{k:v for k,v in c.items() if k!="resume"} for c in store.all("applicants")],
                "actions":engine.actions(),"alerts":store.all("alerts"),"meetings":store.all("meetings"),
                "chat":store.all("chat"),"audit":store.events()}
    @app.post("/api/documents",dependencies=authed)
    def doc(d:Doc): return engine.add_doc(d.title,d.text,d.kind)
    @app.post("/api/documents/upload",dependencies=authed)
    async def doc_upload(file:UploadFile=File(...),kind:str=Form("policy"),title:str=Form("")):
        return engine.add_doc(title or file.filename,document_text(file.filename,await file.read(5_000_001)),kind)
    @app.post("/api/jobs",dependencies=authed)
    def draft(d:Job): return engine.draft(**d.model_dump())
    @app.put("/api/jobs/{job_id}",dependencies=authed)
    def revise(job_id:str,d:Revision): return engine.revise(job_id,**d.model_dump())
    @app.post("/api/chat",dependencies=authed)
    def chat(d:Chat): return engine.chat(d.job_id,d.message)
    @app.post("/api/jobs/{job_id}/actions",dependencies=authed)
    def propose(job_id:str,d:Proposal): return engine.propose(job_id,d.kind,d.payload)
    @app.post("/api/actions/{action_id}/resolve",dependencies=authed)
    def resolve(action_id:str,d:Approval): return engine.resolve(action_id,d.approve)
    @app.post("/api/applications",dependencies=authed)
    def application(d:Application): return engine.add_applicant(**d.model_dump())
    @app.post("/api/applications/upload",dependencies=authed)
    async def upload(job_id:str=Form(...),name:str=Form(...),email:str=Form(...),file:UploadFile=File(...)):
        return engine.add_applicant(job_id,name,email,document_text(file.filename,await file.read(5_000_001)))
    @app.get("/api/applications/{cid}",dependencies=authed)
    def get_application(cid:str): return store.get("applicants",cid)
    @app.post("/api/applications/{cid}/decision",dependencies=authed)
    def decision(cid:str,d:Decision): return engine.decision(cid,**d.model_dump())
    @app.post("/webhooks/applications")
    def webhook(d:Application,x_webhook_secret:str|None=Header(None)):
        if not webhook_secret or not secrets.compare_digest(x_webhook_secret or "",webhook_secret):
            raise HTTPException(401,"Authorized applicant feed required.")
        return {"id":engine.add_applicant(**d.model_dump())["id"]}
    @app.get("/api/jobs/{job_id}/questions",dependencies=authed)
    def questions(job_id:str): return engine.questions(job_id)
    @app.post("/api/monitor",dependencies=authed)
    def run_monitor(): return engine.monitor(0 if toolbox.mode=="demo" else 24)
    @app.post("/api/demo/documents",dependencies=authed)
    def demo_docs():
        if toolbox.mode!="demo": raise HTTPException(403,"Demo only.")
        return {"added":len(seed_docs(engine))}
    @app.post("/api/demo/{job_id}/applications",dependencies=authed)
    def demo_apps(job_id:str):
        if toolbox.mode!="demo": raise HTTPException(403,"Demo only.")
        return {"count":len(seed_applicants(engine,job_id))}
    @app.post("/api/alerts/{aid}/read",dependencies=authed)
    def mark_alert(aid:str):
        a=store.get("alerts",aid);a["read"]=True;return store.put("alerts",a)
    return app
