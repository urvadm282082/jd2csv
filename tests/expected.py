"""Expected values per fixture. Strings: exact match (case-insensitive). Lists ('|' cells): must contain.
'~' prefix: value must contain this text."""

EXPECTED = {
    "01_single_column.pdf": {
        "job_title": "Senior Backend Engineer", "company_name": "~Acme Technologies", "location": "Pune, Maharashtra",
        "work_mode": "Hybrid", "employment_type": "Full-time", "seniority_level": "Senior",
        "exp_min_years": "5", "exp_max_years": "8", "salary_min": "1800000", "salary_max": "2500000",
        "salary_currency": "INR", "salary_period": "year", "deadline": "2027-01-31",
        "contact_email": "careers@acmetech.example.com", "apply_url": "https://acmetech.example.com/careers/123",
        "education": "~Bachelor's degree in Computer Science",
        "required_skills": ["Python", "Go", "PostgreSQL", "Redis", "Kafka", "Docker", "Kubernetes", "AWS"],
        "preferred_skills": ["Terraform", "GitHub Actions"],
        "responsibilities": 4, "requirements": 4, "preferred_qualifications": 2, "benefits": 3,
    },
    "02_two_column.pdf": {
        "job_title": "Data Engineer", "company_name": "Globex Corporation", "location": "London, UK",
        "work_mode": "Remote", "employment_type": "Contract", "department": "Data Platform",
        "exp_min_years": "3", "salary_min": "450", "salary_max": "550", "salary_currency": "GBP",
        "salary_period": "day", "posting_date": "2026-12-02", "deadline": "2027-01-15",
        "contact_email": "talent@globex.example.com",
        "required_skills": ["Python", "Apache Spark", "Airflow", "Snowflake", "dbt", "SQL"],
        "responsibilities": 5, "requirements": 7, "benefits": 3,
    },
    "03_scanned.pdf": {  # OCR: same JD as 01
        "job_title": "Senior Backend Engineer", "company_name": "~Acme Technologies", "location": "Pune, Maharashtra",
        "work_mode": "Hybrid", "employment_type": "Full-time", "exp_min_years": "5", "exp_max_years": "8",
        "salary_min": "1800000", "salary_max": "2500000", "ocr_used": "yes",
        "required_skills": ["Python", "PostgreSQL", "Kafka", "Docker", "AWS"], "responsibilities": 4,
    },
    "04_layered.pdf": {
        "job_title": "Product Manager", "company_name": "Umbrella Health", "location": "Hyderabad, India",
        "employment_type": "Full-time", "exp_min_years": "4", "exp_max_years": "7",
        "required_skills": ["SQL", "A/B Testing", "Looker"], "responsibilities": 4, "requirements": 4,
        "benefits": 2,
        # hidden text that must NOT leak into the output
        "_absent": ["Solidity", "COBOL", "rockstar", "CONFIDENTIAL", "Haskell"],
    },
    "05_table.pdf": {
        "job_title": "Customer Support Executive", "company_name": "Stark Retail Solutions",
        "location": "Chennai, Tamil Nadu", "employment_type": "Full-time", "exp_min_years": "0",
        "exp_max_years": "2", "salary_min": "300000", "salary_max": "420000", "salary_currency": "INR",
        "salary_period": "year", "openings": "12", "required_skills": ["Salesforce", "Excel"],
        "responsibilities": 3, "requirements": 4, "benefits": 3,
    },
    "06_image_text.pdf": {
        "job_title": "UX Designer", "company_name": "Hooli Labs", "location": "~Austin, TX",
        "work_mode": "Remote", "salary_min": "95000", "salary_max": "120000", "salary_currency": "USD",
        "salary_period": "year", "ocr_used": "yes", "required_skills": ["Figma", "UI/UX", "Agile"],
        "benefits": 4,  # comes from OCR of the picture
    },
    "07_word.docx": {
        "job_title": "Marketing Manager", "company_name": "~Initech", "location": "Bengaluru, India",
        "employment_type": "Full-time", "exp_min_years": "6", "salary_min": "1500000", "salary_max": "2000000",
        "salary_currency": "INR", "salary_period": "year", "deadline": "2027-02-20",
        "apply_url": "https://initech.example.com/jobs/mm-blr",
        "required_skills": ["SEO", "SEM", "HubSpot", "Google Analytics"],
        "responsibilities": 3, "requirements": 3, "benefits": 3,
    },
    "08_plain.txt": {
        "job_title": "Junior Python Developer", "company_name": "Wayne Enterprises", "location": "Austin, TX",
        "work_mode": "On-site", "employment_type": "Full-time", "seniority_level": "Entry",
        "exp_min_years": "1", "exp_max_years": "2", "salary_min": "35", "salary_max": "45",
        "salary_currency": "USD", "salary_period": "hour", "contact_email": "jobs@wayne.example.com",
        "required_skills": ["Python", "SQL"], "preferred_skills": ["Django", "Flask"],
        "responsibilities": 2, "benefits": 1,
        "_absent_in": {"salary_min": ["401"]},
    },
    "09_markdown.md": {
        "job_title": "Data Analyst Intern", "company_name": "Stark Labs", "location": "India", "work_mode": "Remote",
        "employment_type": "Internship", "seniority_level": "Intern", "salary_min": "25000",
        "salary_currency": "INR", "salary_period": "month", "deadline": "2027-01-05",
        "contact_phone": "+91 98765 43210",
        "required_skills": ["Power BI", "SQL", "Python", "Excel"], "preferred_skills": ["Tableau", "Looker"],
        "responsibilities": 3, "requirements": 3, "preferred_qualifications": 2,
    },
}
