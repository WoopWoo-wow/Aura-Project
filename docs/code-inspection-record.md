#	Item inspected	Issue found	Fix	Status
1	db/05_warehouse_etl.sql	Stray text cd .. typed into the error handler (SQLERRMcd ..)	Restored the committed version	Fixed

2	.env / Gemini config	Default model gemini-2.5-flash returned 404	Set GEMINI_MODEL in .env	Fixed

3	backend/requirements.txt	Missing bcrypt and PyJWT, scikit-learn not pinned	Added both and pinned scikit-learn==1.9.1	Fixed

4	sleep_logs data	One old row had no risk_level	ETL quality check rejects and counts it	Fixed

5	frontend/package.json	recharts was missing, so the dashboard failed to load	Added the dependency	Fixed