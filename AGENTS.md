# GPT Drive Codex development

All implementation and evidence belong to this independent project. Reference repositories and their live mirrors are read-only. Runtime transport is Google Drive Desktop local filesystem; a Drive connector is emergency-only, never the default.

Run `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` after CLI changes. Use isolated test roots. Preserve existing rules and project data during install/init/detach; no remote publishing or global installation without authorization.
