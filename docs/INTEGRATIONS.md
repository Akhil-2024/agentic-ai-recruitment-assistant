# Authorized integrations

The server is a single-tenant local prototype. Do not expose it directly to the internet. Live mode requires an `APP_API_KEY` (bearer token) and configured gateways. Use encrypted transport, a scoped service token, safe credential storage and an authorized employer/ATS partner API. A separate `WEBHOOK_SECRET` authenticates inbound applications. Do not share bearer keys publicly. No scraping or personal account automation is included.

## Gateway contract

The tool layer POSTs the configured HTTPS endpoint for the operation. It sends:
```http
Authorization: Bearer <gateway-token>
Idempotency-Key: <action-id>:<step>
Content-Type: application/json
```
```json
{
  "operation": "calendar",
  "idempotency_key": "action-id:calendar",
  "payload": {
    "candidate_id": "synthetic-id",
    "email": "applicant@example.test",
    "role": "Backend Engineer",
    "start": "2027-02-01T10:00:00+00:00",
    "end": "2027-02-01T10:45:00+00:00",
    "interviewer": "host@example.test",
    "kind": "interview"
  }
}
```
Return HTTP 2xx only when the gateway has accepted or reconciled the request and can identify it:
```json
{"status":"accepted","external_id":"provider-event-or-request-id"}
```
Return non-2xx for blocked, rejected or uncertain operations. A gateway must persist each idempotency key and return the same receipt on retry rather than repeat a side effect. Provider outages can create uncertain state: reconcile it through the provider before retry. The app saves completed step receipts. Requests with missing credentials fail closed.

| Operation | Gateway implementation responsibility |
| --- | --- |
| posting:linkedin | Use approved LinkedIn Talent API or authorized ATS integration; create/update using job ID and version; preserve external listing ID. |
| posting:naukri | Use Naukri-authorized employer/ATS integration; create/update and track listing ID. |
| calendar | Check provider free/busy for interviewer, candidate if authorized, and desired slot. Create event only if free; return event ID. |
| mail | Send approved subject/body to specified recipient through authorized provider, deduplicate with idempotency key. |
| hrms | Create reviewed HR record/IT/laptop requests; return request ID. Do not grant privileged access autonomously. |

The posting payload contains job_id, operation (create/update), role, location, employment, JD version, draft and channels. The mail payload contains to, subject and body. HRMS contains candidate ID, name, email, role and requested tasks. Do not log private payloads in a public system.

## Inbound application feed
With `WEBHOOK_SECRET` set, an authorized integration may send:
```http
POST /webhooks/applications
X-Webhook-Secret: <application-feed-secret>
Content-Type: application/json
```
```json
{
  "job_id":"existing-posted-job-id",
  "name":"Fictional Candidate",
  "email":"candidate@example.test",
  "resume":"Experience with Python, SQL and REST API development.",
  "source":"authorized-ats",
  "external_id":"application-001"
}
```
The app deduplicates by job and email, or same source/external ID. It extracts evidence and leaves the application in review. No automatic decisions.

## Manual mode
Select Manual as a posting channel to generate an approved job package. Copy it into an employer account yourself. In live mode that is labeled manual-ready rather than falsely marking a listing as posted. To ingest applications from manual postings, integrate an authorized employer gateway or extend with a verified manual posting confirmation workflow.

## Production additions
Per-user identity and roles, audit access controls, encrypted data and backups, retention/deletion policy, recovery from partial failures, durable worker queue, consent and notice, accessible candidate experience, controlled provider callbacks, calendar free/busy authorization, acceptance verification, provider-specific tests, rate limits and monitoring. Keep all real records out of the public repository.
