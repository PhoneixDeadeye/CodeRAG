# ADR 0004 · Lock runtime and test dependencies separately

## Decision

The release target is Linux x86-64 on CPython 3.11. Windows x86-64 on CPython 3.11 has its own reproducible developer environment. The operating systems use different native wheels. The Linux runtime includes the CPU-only PyTorch wheel for reranking. The production image installs the runtime lock with pip hash verification. Developer and CI locks also include pytest, coverage, lint and load tooling. The retained direct requirements support further resolutions on other platforms.

Use uv 0.13.9 to regenerate the locks after changing a direct requirement. Review all transitive changes and run the offline backend tests, PostgreSQL/Qdrant tests, advisory checks and image smoke before releasing.

```sh
uv pip compile requirements.txt --python-platform x86_64-unknown-linux-gnu --python-version 3.11 --generate-hashes -o requirements-linux.lock
uv pip compile requirements-dev.in --python-platform x86_64-unknown-linux-gnu --python-version 3.11 --generate-hashes -o requirements-linux-dev.lock
uv pip compile requirements-dev.in --python-platform windows --python-version 3.11 --generate-hashes -o requirements-win-dev.lock
```

The advisory lookup uses the version from the pinned CPU wheel filename because pip-audit skips direct URLs and Trivy's pip parser omits this entry. Run `python scripts/audit_lock.py /path/to/temporary/requirements.txt` and use that manifest with both scanners. Hash verification still uses the original lock at installation. The lookup covers PyPI advisories for the upstream torch version. OS packages and libraries inside binary wheels also need an image scan.

LangChain Classic supplies the existing conversational retrieval chain and bounded memory. This retains the retrieval and chat contracts during the Pydantic 2 migration. The community collection includes deprecated integrations. A future migration can replace them individually under the same retrieval and tenant-isolation tests.
