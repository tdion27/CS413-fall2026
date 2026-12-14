"""Application-managed authentication: accounts, passwords, sessions, CSRF.

Nothing in this package imports Flask except ``auth.http`` (the thin glue
that reads cookies and headers). The rest is plain Python that takes a
``studio_db.db.Database`` and returns values or raises ``ApiError``.
"""
