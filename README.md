# Agentic AI Recruitment Assistant (HireFlow)

An academic, end-to-end agentic AI project for simplifying recruitment through company-document retrieval, a stateful conversational assistant, résumé evidence extraction, human-approved tool execution, proactive alerts and an auditable hiring workflow.

**Try it locally without an LLM key or hiring-platform account.** The default demo uses fictional records and simulated tool receipts; it never sends messages or external requests. An optional LLM drafts job descriptions from retrieved company documents. Live tool adapters accept authorized employer integration gateways.

## What it does

| Recruiter task | Implementation |
| --- | --- |
| “I want to hire a backend engineer” | Retrieve relevant company job descriptions/policies; create a JD draft and persist the role. |
| Post job | Choose LinkedIn/Naukri/manual; preview an exact version and require approval before any posting tool runs. |
| Monitor applications | Receive résumé uploads or authorized application webhooks; deduplicate applications; run background checks every minute. |
| Improve low application volume | Flag application volume vs target, recommend clarifying essential skills and additional authorized channels; edit and version the JD; require new approval. |
| Screen résumés | Parse PDF/DOCX/TXT and extract transparent job-related skill mention checklists. No scores, automatic ranking or rejection. |
| Shortlisting | Recruiter reviews the checklist and original résumé, records a decision and confirms availability. |
| Interviews | Propose a slot, check stored calendar conflicts, approve calendar and invitation mail tools; retrieve prior interview questions and show upcoming meeting alerts. |
| Offers | Human selects a candidate after an interview; assistant drafts the offer using explicitly approved terms. Approval is required to send. |
| Onboarding | Record verified offer acceptance; request HR record, IT access review, laptop provisioning and welcome email. Optionally schedule an introductory meeting. |
| Memory / accountability | SQLite stores jobs, source passages, versions, applications, approvals, tool receipts, chat, alerts and audit events. |

## Architecture

```mermaid
flowchart TD
    U[Recruiter chat and dashboard] --> API[FastAPI]
    API --> O[Stateful workflow orchestrator]
    D[Company docs PDF DOCX TXT MD] --> R[Document parser and lexical retrieval]
    R --> JD[JD draft agent: optional LLM or template]
    O --> JD
    A[Authorized application webhook or upload] --> P[Resume parser and evidence extractor]
    O --> P
    P --> H[Human review and decisions]
    JD --> G[Versioned action proposal]
    H --> G
    G --> AP{Recruiter approves exact payload?}
    AP -->|No| STOP[Stop]
    AP -->|Yes| T[Tool execution with idempotency keys and receipts]
    T --> L[LinkedIn / Naukri authorized gateway]
    T --> C[Calendar gateway]
    T --> M[Email gateway]
    T --> HR[HRMS gateway]
    O <--> S[(SQLite durable memory)]
    T --> S
    MON[Periodic monitoring] --> S
    MON --> AL[Low-volume, review and meeting alerts]
    AL --> U
```

The application implements explicit stateful orchestration rather than relying on uncontrolled LLM tool calls. In demo mode, retrieval is lexical and the chat intent router is deterministic. The LLM is optional and handles JD drafting only; it does not receive candidate résumés or choose applicants.

## Quick start

Requires Python 3.11+.

```bash
git clone https://github.com/Akhil-2024/agentic-ai-recruitment-assistant.git
cd agentic-ai-recruitment-assistant
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn recruitment.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. Swagger API: <http://127.0.0.1:8000/docs>.

Docker option:

```bash
cp .env.example .env
docker compose up --build
```

The Docker service binds to localhost only. To use .env with Uvicorn directly, export the variables in your shell (or install python-dotenv and use `--env-file .env`).

## Demo: from hiring request to onboarding

1. In **Company knowledge**, load fictional company documents (or upload your own sanitized old JDs and policies).
2. In **Workspace**, type **I want to hire a backend engineer**. Review the retrieved source passages, generated JD, location and criteria. Save a revision if needed.
3. Type **post to LinkedIn and Naukri**, or choose the channels and request approval. Inspect the JD and channels in **Approvals**, then approve. In demo, receipts are clearly marked simulated.
4. In **Applications**, load six fictional applications, or upload a résumé. Open each evidence checklist and original extracted text; record recruiter decisions. Nothing is automatically shortlisted or rejected.
5. In **Activity & alerts**, run the monitor to demonstrate immediate low-volume alerts (the background live threshold is 24 hours). Review recommendations, save a new JD version and republish through fresh approval if appropriate.
6. Record a shortlist decision for a candidate, confirm availability, propose a future interview start/end and host email, then approve in **Approvals**. Open **Interviews** for questions and the meeting list.
7. After an interview, manually mark the candidate interviewed and selected. Enter explicitly approved compensation/start date/terms and review the proposed offer. Approve sending.
8. Record verified offer acceptance. Request onboarding and approve. HRMS and mail tools return demo receipts, and the applicant stage advances. Optionally propose an intro meeting.
9. Inspect audit events, restart the server, and verify conversation history and workflow state persist.

## Tool integration and configuration

| Tool | Demo | Live setup |
| --- | --- | --- |
| LLM | Retrieval-based template | Set `LLM_API_KEY`, `LLM_MODEL`, optional HTTPS `LLM_BASE_URL` for an OpenAI-compatible API. Company excerpts are sent to that model; use only approved documents. |
| LinkedIn jobs | Simulated receipt | `LINKEDIN_BRIDGE_URL` / `LINKEDIN_BRIDGE_TOKEN`; authorized employer or ATS partner integration. |
| Naukri jobs | Simulated receipt | `NAUKRI_BRIDGE_URL` / `NAUKRI_BRIDGE_TOKEN`; approved employer/ATS integration. |
| Calendar | Local conflict checking and simulated event | `CALENDAR_BRIDGE_URL` / `CALENDAR_BRIDGE_TOKEN`; gateway checks provider free/busy then creates event. |
| Email | Simulated receipt | `MAIL_BRIDGE_URL` / `MAIL_BRIDGE_TOKEN`, authorized Gmail/Outlook/transactional mail adapter. |
| HRMS | Simulated request | `HRMS_BRIDGE_URL` / `HRMS_BRIDGE_TOKEN`, authorized HR/IT service. |
| Resume parser | Real local parsing | Same local PDF, DOCX, TXT and MD extraction; scanned PDFs require OCR first. |
| Applications | Upload / synthetic examples | Authorized employer gateway POSTs `/webhooks/applications` with `X-Webhook-Secret`. |

For LinkedIn, access to job posting and application integration is restricted to approved partners/programs; consult [LinkedIn Talent Solutions documentation](https://learn.microsoft.com/en-us/linkedin/talent/). For Naukri, use an approved employer integration or the manual export path rather than inventing a public API or scraping.

**No provider credentials are included.** Real posting, mailing, scheduling and HRMS integrations have not been tested against actual company accounts. A live gateway is a real HTTPS request interface, not a bundled provider partner account. The manual channel exports/approves the JD text but cannot verify external posting.

See [integration contract](docs/INTEGRATIONS.md) for payloads and authorization. See [architecture and interview guide](docs/ARCHITECTURE.md) for a simple step-by-step explanation.

## Tests

```bash
python -m unittest discover -s tests -v
```

The local suite covers document retrieval, API auth, persistent chat, posting approval, stale revisions, rejection, evidence extraction, human transitions, calendar conflict, offer acceptance, onboarding, webhook auth, alerts, deduplication and fail-closed live configuration. GitHub Actions runs this suite on pushes and pull requests.

## Project layout

```text
recruitment/
  api.py          API and background monitoring
  core.py         state, retrieval, evidence, workflow and approvals
  tools.py        optional LLM and demo/live tool boundary
  seed.py         fictional company docs and applicants
  main.py         server entry point
web/              interactive recruiter dashboard
tests/            automated workflow and API checks
docs/             architecture, integration contract and limitations
Dockerfile        container image
compose.yaml      local deployment
.env.example      configuration template
```

## Limitations and responsible use

This is an academic prototype, not an unattended hiring product. It does not make employment decisions. The same recruiter controls shortlist, final selection and offer acceptance. A skill mention does not prove skill or absence; extraction can miss synonyms, abbreviations, scanned images or context. Evaluate all applicants consistently, review raw evidence, and provide accommodations. No demographic matching, automated ranking, rejection or personality inference.

The single-workspace SQLite app uses simple optional bearer authorization (mandatory live) and in-process locks; run one worker. Before real employee/candidate data or production rollout, add tenant isolation, SSO/RBAC, encryption and retention/deletion, full review of security and local requirements, accessible UI testing, authorized provider credential management, delivery/acceptance reconciliation, provider idempotency and durable background jobs. Demo data must not be mixed with real candidate records. Never commit company documents, résumés, secrets or the SQLite database to GitHub. Monitor alerts are local dashboard notifications, not external reminders. HRMS receipts indicate requests, not proof of physical laptop provisioning or granted access.

## Resume description

**Agentic AI Recruitment Assistant | Python, FastAPI, RAG, LLMs, SQLite**

- Developed a stateful recruitment assistant with company-document retrieval, contextual JD generation, résumé evidence extraction and proactive hiring pipeline monitoring.
- Implemented recruiter-approved tool workflows for job posting, interviews, offers and onboarding using persistent memory, versioned approvals and configurable external API gateways.
