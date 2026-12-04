NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"
APPLICATION_STATUSES = "'saved', 'applied', 'interview', 'offer', 'rejected', 'withdrawn'"

MIGRATIONS = (
    (
        f"""CREATE TABLE jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT {NOW},
            updated_at TEXT NOT NULL DEFAULT {NOW}
        )""",
        """CREATE TABLE job_sources (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            provider TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            UNIQUE (provider, provider_id)
        )""",
        "CREATE INDEX job_sources_job ON job_sources(job_id)",
        """CREATE TABLE job_source_records (
            source_id INTEGER NOT NULL REFERENCES job_sources(id) ON DELETE CASCADE,
            data TEXT NOT NULL,
            PRIMARY KEY (source_id, data)
        )""",
        f"""CREATE TABLE search_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            preferences TEXT NOT NULL,
            providers TEXT NOT NULL,
            metrics TEXT NOT NULL,
            includes_cv_evidence INTEGER NOT NULL CHECK (includes_cv_evidence IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT {NOW}
        )""",
        """CREATE TABLE search_run_jobs (
            run_id INTEGER NOT NULL REFERENCES search_runs(id) ON DELETE CASCADE,
            job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            position INTEGER NOT NULL CHECK (position >= 1),
            job_snapshot TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('evaluated', 'failed', 'skipped', 'insufficient_description')),
            rank INTEGER CHECK (rank >= 1),
            description_quality TEXT NOT NULL CHECK (description_quality IN ('full', 'partial', 'missing')),
            reason TEXT,
            PRIMARY KEY (run_id, job_id),
            UNIQUE (run_id, position)
        )""",
        "CREATE INDEX search_run_jobs_job ON search_run_jobs(job_id)",
        f"""CREATE TABLE assessments (
            run_id INTEGER NOT NULL,
            job_id INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('evaluated', 'failed')),
            compatibility_score REAL CHECK (compatibility_score BETWEEN 0 AND 100),
            evidence_coverage_score REAL CHECK (evidence_coverage_score BETWEEN 0 AND 100),
            unmet_required_count INTEGER CHECK (unmet_required_count >= 0),
            scoring_algorithm_version TEXT NOT NULL,
            diagnostics TEXT,
            cv_evidence TEXT,
            created_at TEXT NOT NULL DEFAULT {NOW},
            PRIMARY KEY (run_id, job_id),
            FOREIGN KEY (run_id, job_id) REFERENCES search_run_jobs(run_id, job_id) ON DELETE CASCADE,
            CHECK (
                (status = 'evaluated' AND compatibility_score IS NOT NULL
                    AND evidence_coverage_score IS NOT NULL AND unmet_required_count IS NOT NULL)
                OR (status = 'failed' AND compatibility_score IS NULL
                    AND evidence_coverage_score IS NULL AND unmet_required_count IS NULL AND cv_evidence IS NULL)
            )
        )""",
        "CREATE INDEX assessments_job ON assessments(job_id, run_id DESC)",
        f"""CREATE TABLE applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ({APPLICATION_STATUSES})),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT {NOW},
            updated_at TEXT NOT NULL DEFAULT {NOW}
        )""",
        "CREATE INDEX applications_status ON applications(status, id DESC)",
        f"""CREATE TABLE application_status_history (
            id INTEGER PRIMARY KEY,
            application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ({APPLICATION_STATUSES})),
            changed_at TEXT NOT NULL DEFAULT {NOW}
        )""",
        "CREATE INDEX application_history_application ON application_status_history(application_id, id)",
    ),
)
