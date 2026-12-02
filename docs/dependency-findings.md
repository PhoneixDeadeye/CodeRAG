# Python dependency findings

The 21 November 2026 Trivy scan of the direct requirements produced these 47 matches. Exposure describes the application code path. It does not establish exploitability. Fixed versions are the alternatives reported by the scanner for each advisory.

| Package | Baseline | Advisory | Severity | Fixed versions | Application exposure | Remediation |
|---|---|---|---|---|---|---|
| black | 26.1.0 | CVE-2026-114134 | HIGH | 26.10.1 | Developer tooling only. | Removed |
| black | 26.1.0 | CVE-2026-32274 | HIGH | 26.3.1 | Developer tooling only. | Removed |
| cryptography | 44.0.0 | CVE-2026-26007 | HIGH | 46.0.5 | Credential encryption uses Fernet. No certificate verification or PKCS7 endpoint identified. | 50.0.2 |
| cryptography | 44.0.0 | CVE-2026-69247 | HIGH | 50.0.0 | Credential encryption uses Fernet. No certificate verification or PKCS7 endpoint identified. | 50.0.2 |
| cryptography | 44.0.0 | CVE-2026-69249 | HIGH | 49.0.0 | Credential encryption uses Fernet. No certificate verification or PKCS7 endpoint identified. | 50.0.2 |
| cryptography | 44.0.0 | GHSA-537c-gmf6-5ccf | HIGH | 48.0.1 | Credential encryption uses Fernet. No certificate verification or PKCS7 endpoint identified. | 50.0.2 |
| gitpython | 3.1.43 | CVE-2026-78676 | CRITICAL | 3.1.59 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-114145 | HIGH | 3.2.1 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-42215 | HIGH | 3.1.47 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-42284 | HIGH | 3.1.47 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-44243 | HIGH | 3.1.48 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-44244 | HIGH | 3.1.49 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-67322 | HIGH | 3.1.52 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-67323 | HIGH | 3.1.51 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-67325 | HIGH | 3.1.51 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-69097 | HIGH | 3.1.53 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-76218 | HIGH | 3.1.58 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-76219 | HIGH | 3.1.58 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-76220 | HIGH | 3.1.58 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-76222 | HIGH | 3.1.58 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-78675 | HIGH | 3.1.59 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-78677 | HIGH | 3.1.59 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-87817 | HIGH | 3.1.60 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | CVE-2026-87819 | HIGH | 3.1.60 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-23mf-xhv8-69c2 | HIGH | 3.2.0 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-3f7w-8rr8-f37f | HIGH | 3.1.57 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-6p8h-3wgx-97gf | HIGH | 3.1.54 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-94p4-4cq8-9g67 | HIGH | 3.1.55 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-f9j4-qggq-h239 | HIGH | 3.2.0 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-fjr4-x663-mwxc | HIGH | 3.1.54 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-jm78-9fvv-mhgr | HIGH | 3.1.58 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-m64x-33q8-m5h7 | HIGH | 3.2.0 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-mv93-w799-cj2w | HIGH | 3.1.50 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-r9mr-m37c-5fr3 | HIGH | 3.1.54 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| gitpython | 3.1.43 | GHSA-w8jc-g24h-crhw | HIGH | 3.2.0 | Ingest clones untrusted repositories. Exposure depends on the Git operation and input. | 3.2.1 |
| langchain | 0.2.0 | CVE-2026-45134 | HIGH | 0.3.30 | Prompt and conversation chains execute on the query path. Templates are application-owned. | Replaced by langchain-classic 1.1.0 |
| langchain-community | 0.2.0 | CVE-2024-5998 | HIGH | 0.2.4 | Loaders, BM25 and reranking are used. Sparse indexes use JSON and no XML loader is selected. | 0.4.2 |
| langchain-community | 0.2.0 | CVE-2025-6984 | HIGH | 0.3.27 | Loaders, BM25 and reranking are used. Sparse indexes use JSON and no XML loader is selected. | 0.4.2 |
| langchain-core | 0.2.43 | CVE-2025-68664 | CRITICAL | 1.2.5, 0.3.81 | User content passes through fixed prompt templates. No user-defined template or prompt-file loading identified. | 1.8.4 |
| langchain-core | 0.2.43 | CVE-2025-65106 | HIGH | 1.0.7, 0.3.80 | User content passes through fixed prompt templates. No user-defined template or prompt-file loading identified. | 1.8.4 |
| langchain-core | 0.2.43 | CVE-2026-34070 | HIGH | 1.2.22 | User content passes through fixed prompt templates. No user-defined template or prompt-file loading identified. | 1.8.4 |
| langchain-core | 0.2.43 | CVE-2026-44843 | HIGH | 1.3.3, 0.3.85 | User content passes through fixed prompt templates. No user-defined template or prompt-file loading identified. | 1.8.4 |
| python-jose | 3.5.0 | CVE-2026-85394 | CRITICAL | None reported | Access, refresh and guest tokens use symmetric keys and explicitly selected algorithms. | Replaced by PyJWT 2.15.1 |
| python-multipart | 0.0.20 | CVE-2026-24486 | HIGH | 0.0.22 | Public login and authenticated upload parse form input. | 0.0.34 |
| python-multipart | 0.0.20 | CVE-2026-42561 | HIGH | 0.0.27 | Public login and authenticated upload parse form input. | 0.0.34 |
| python-multipart | 0.0.20 | CVE-2026-53539 | HIGH | 0.0.30 | Public login and authenticated upload parse form input. | 0.0.34 |
| sentence-transformers | 5.1.0 | CVE-2026-68770 | CRITICAL | 5.6.0 | The optional reranker loads the operator-configured model. | 6.3.0 |
