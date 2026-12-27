"""Fictional company materials and candidate fixtures. No real applicant data."""
DOCS=[
 ("Backend Engineer — previous JD","jd","Backend Engineer\nBuild REST APIs, maintain services, design SQL schemas, write tests and collaborate with product teams.\nRequired skills: Python, REST API, SQL, Git\nPreferred: Docker and CI/CD. Confirm any role-specific requirements with the manager."),
 ("Engineering hiring policy","policy","Hiring policy: use job-related skills only; recruiter confirms every shortlist, interview and offer. Backend engineer candidates may request accommodations. Do not infer ability from demographics or gaps. Confirm compensation and work location before publication."),
 ("Backend Engineer — question bank","questions","Backend Engineer interview questions:\nHow do you design a versioned REST API?\nWhat is a SQL index and when should you use one?\nHow do you handle Python exceptions in production?\nDescribe your Git review workflow."),
 ("Onboarding checklist","onboarding","After confirmed acceptance, request HR record creation, least-privilege IT access, laptop provisioning and a welcome email."),
 ("Offer workflow","offer","Human-approved compensation, work location, start date and other terms are mandatory before offer communication.")
]
SAMPLES=[
 ("Demo Applicant 01","applicant01@example.test","Created Python services. Designed REST API endpoints and SQL queries. Used Git for code reviews."),
 ("Demo Applicant 02","applicant02@example.test","Implemented Java and Spring services. Used SQL for data storage and Git for version control."),
 ("Demo Applicant 03","applicant03@example.test","Python automation, REST API integrations, SQL indexing, Git and Docker."),
 ("Demo Applicant 04","applicant04@example.test","Built data workflows using Python and SQL. Documented testing and monitoring."),
 ("Demo Applicant 05","applicant05@example.test","Built frontend components with JavaScript and accessibility tests. Used Git."),
 ("Demo Applicant 06","applicant06@example.test","Developed services in Go and used REST API endpoints; maintained Git repositories.")
]
def seed_docs(engine):
    existing={d["title"] for d in engine.s.all("docs")}
    return [engine.add_doc(t,x,k) for t,k,x in DOCS if t not in existing]
def seed_applicants(engine,job_id):
    return [engine.add_applicant(job_id,n,e,r,"synthetic_demo") for n,e,r in SAMPLES]
