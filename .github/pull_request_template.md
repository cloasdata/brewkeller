## Summary

- What changed and why:

## Verification

- [ ] `python scripts/check_version.py` passes
- [ ] `ruff check backend/src backend/tests` passes with 0 errors
- [ ] `pytest backend -v` passes
- [ ] `npm --prefix frontend run build` succeeds

## Safety & Quality Checklist

- [ ] Database changes include idempotent migrations in `backend/src/brewkeller/db/session.py` and tests in `backend/tests/test_migrations.py`
- [ ] User-facing UI text supports both German and English (`useI18n()`) and Light/Dark palettes
- [ ] Public QR routes (`/p/:token`, `/t/:token`) preserve recipe and blind-tasting privacy
- [ ] `CHANGELOG.md` (`[Unreleased]`) and `docs/DEPLOYMENT.md` / `README.md` updated if needed
- [ ] No `.env`, `*.sqlite3`, secrets, or build artifacts staged
