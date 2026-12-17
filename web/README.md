# Nagaralytix

**Bengaluru Civic Complaint Intelligence**

This Flask app extends the Bengaluru Civic Complaints Analytics repository and reads its existing `bengaluru_civic_complaints_demo` database. It does not recreate or alter tables.

## Setup (PowerShell)

```powershell
cd "$env:USERPROFILE\Desktop\bengaluru-civic-complaints-analytics"
py -m venv web\.venv
web\.venv\Scripts\python.exe -m pip install -r web\requirements.txt
Copy-Item web\.env.example web\.env
notepad web\.env
```

Set the MySQL connection values and a private `FLASK_SECRET_KEY` in `web\.env`. Keep the file private.

## Run

```powershell
web\.venv\Scripts\python.exe web\app.py
```

Open <http://127.0.0.1:5001>. Keep the terminal open while using the app. `/health/db` reports whether the database connection is active.

## Complaint intake

On the dashboard, enter the complaint title and description. Nagaralytix predicts category and subcategory from the report text, assigns the most common agency for that category, and sets the initial status to `Submitted`. The category and status are not selectable on the create form. Ward is required; location and address are optional. If GPS coordinates are omitted, the existing schema's required coordinate fields use the central Bengaluru map point.

The dashboard includes searchable and filterable complaint management with pagination and edit/delete actions. Existing reports retain editable category and status fields.

Bootstrap and Chart.js load from their public CDNs.
