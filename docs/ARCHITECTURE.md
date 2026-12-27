# Architecture and step-by-step implementation

## Problem and goal
Recruiters repeat many administrative tasks: write a JD, manage listings, read resumes, coordinate interviews, prepare offer letters and arrange onboarding. The assistant coordinates these tasks, maintains context and proactively flags delays, while recruiters make employment decisions.

## Components
1. **Dashboard and chat:** collects hiring intent, displays jobs, applicants, approvals, calendar and alerts.
2. **Orchestrator:** routes chat intents to the correct workflow, validates inputs and candidate stages, proposes actions and saves state.
3. **Company knowledge:** extracts text from PDF/DOCX/TXT/MD and splits into overlapping passages. Query words retrieve matching passages with source IDs and scores. Optional LLM generates a draft with retrieved context; the template fallback lets the demo work offline.
4. **Evidence extractor:** matches explicit approved skill phrases in résumé text. It does not predict suitability; show every applicant for human review and preserve original extracted text for verification.
5. **Approval boundary:** exact payloads have IDs, immutable JD versions and candidate stage checks. No outbound side effect before approval. Every successful tool step has a receipt, making retries resumable through the idempotency key.
6. **Tool boundary:** simulated receipts by default; authorized live HTTPS gateways with verified acceptance responses. External tools cannot execute directly from untrusted model output or résumé content.
7. **Memory:** SQLite holds all workflow objects and audit events, allowing restart recovery.
8. **Monitoring:** background job checks every minute for low volume after 24 hours, unreviewed applicants, upcoming meetings and pending offer responses. A demo-only immediate monitor supports demonstration.

## Workflow stages
```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> PostingApproval
    PostingApproval --> Draft: rejected or revised
    PostingApproval --> Posted: approved receipt
    Posted --> RevisionDraft: recruiter edits
    RevisionDraft --> PostingApproval: new version
    Posted --> ApplicationReview: receives application
    ApplicationReview --> Shortlisted: human decision
    ApplicationReview --> NotSelected: human decision
    Shortlisted --> InterviewScheduled: approved calendar and mail
    InterviewScheduled --> Interviewed: human records completion
    Interviewed --> Selected: human decision
    Interviewed --> NotSelected: human decision
    Selected --> OfferSent: approved terms and mail
    OfferSent --> Accepted: human verifies acceptance
    OfferSent --> Declined: human verifies decline
    Accepted --> Onboarding: approved HRMS and welcome mail
```

## Implementation steps
1. Define the job, document, application, action, meeting, alert and audit record types.
2. Build a durable SQLite store and lock concurrent workflow updates.
3. Implement document parsing and retrieval with source references.
4. Build job-drafting logic with a local fallback and optional LLM.
5. Add version control, approval validation and explicit posting channels.
6. Build the applicant intake API and authenticated webhook; use synthetic fixtures for tests.
7. Extract evidence against recruiter-confirmed job skills instead of assigning scores.
8. Add human-controlled stage transitions and notes; require confirmed availability.
9. Create calendar, mail, HRMS and posting adapters; persist each tool receipt.
10. Add conflict checking, interview question retrieval, offer drafting and onboarding requests.
11. Implement periodic monitoring and contextual JD-revision recommendations.
12. Expose a REST API and dashboard; test the end-to-end workflow and failure paths.

## How it addresses typical chatbot problems

| Limitation of an ordinary chatbot | HireFlow design |
| --- | --- |
| Reactive only | Scheduled monitor checks candidate volume and upcoming meetings even when the user is not chatting. |
| No memory | Jobs, chat, versions, candidate stages, tool receipts and alerts survive restarts. |
| Generic advice | Retrieval finds company-specific source passages; runtime state makes advice job-specific. |
| Cannot act | Approved tools create demo receipts or submit authorized external gateway requests. |
| Cannot adapt | Low response alerts prompt role-specific revisions, and a new approved JD version can be published. |

## Interview explanation
“I built a stateful agentic recruitment assistant that coordinates the hiring process. The user requests a role, the system retrieves relevant previous job descriptions and policies, and a generator prepares a sourced draft. A deterministic orchestrator maintains memory and validates job state and approvals. After posting, the system parses applications and produces transparent skill evidence for a recruiter to review. Recruiters select candidates, and the assistant handles scheduling, reminders, offer drafts and onboarding requests using tools. A periodic monitor alerts recruiters to low application counts or upcoming meetings. I used mock integrations to demonstrate the full workflow without real employer credentials and configurable HTTPS gateways for a future live setup.”

## Evaluation
Measure workflow success and correctness rather than making unverified claims about hiring accuracy. Test all required approvals, conflicts, stale JD versions, duplicate applicants, persistence, tool idempotency, fail-closed integration handling and alert deduplication. Evaluate retrieval relevance and extraction precision/recall with independently annotated, consented or synthetic examples before deployment. Measure latency per stage and audit completeness. Do not claim that matching skill phrases predicts job performance.
