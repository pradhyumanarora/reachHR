# ReachHR

Selenium CLI for previewing or sending personalized LinkedIn connection
invitations to technical recruiters.

## Setup

```powershell
cd C:\Users\pradarora\MyFiles\ReachHR
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Selenium Manager automatically obtains a compatible ChromeDriver. The first
run opens Chrome using `.chrome-profile`; sign in to LinkedIn in that window.
The login is retained for later runs.

## Input CSV

The required column is `company`. The optional `limit` column overrides the
command-line default. Add `linkedin_url` when the company name does not map
cleanly to its LinkedIn company slug:

```csv
company,limit,linkedin_url
Google,2,https://www.linkedin.com/company/google/
Amazon,2,https://www.linkedin.com/company/amazon/
```

Copy `sample_companies.csv` to the ignored `companies.csv` file and add your
private target list there.

## Preview first

```powershell
python reach_hr.py sample_companies.csv --per-company 3
```

Preview mode prints the selected recruiters and notes without sending
invitations.

For every CSV row, ReachHR:

1. Opens the LinkedIn company page.
2. Resolves its numeric company ID from the employee link.
3. Searches people with that company as their **current company**.
4. Applies LinkedIn's **Actively hiring** filter.
5. Opens each selected profile's LinkedIn invitation workflow and prepares or
   sends the note.

This flow does not use company-name keyword matching, so people whose company
appears only in past experience are excluded by LinkedIn's `currentCompany`
filter.

## Send invitations

```powershell
python reach_hr.py sample_companies.csv --per-company 3 --send
```

Useful options:

- `--rev` to process the final CSV row first
- `--location India`
- `--min-delay 5 --max-delay 10`
- `--headless` after a login has been saved
- `--note-template "Hi {first_name}, ... at {company} ..."`
- `--debug` to show detailed diagnostics in the console
- `--log-file .\logs\reach_hr.log` to choose the diagnostic log location

For a long list that should run from bottom to top:

```powershell
python reach_hr.py companies.csv --rev --send
```

The script writes all previews, successful sends, and failures to
`outreach_log.csv`. Previously sent profile URLs are skipped on later runs.
Detailed execution logs are always written to `reach_hr.log`; console output
uses concise INFO messages unless `--debug` is supplied.

Keep the Chrome window opened by ReachHR running until the command finishes.
Closing it manually ends the Selenium session and stops the remaining targets.

## Code layout

- `reach_hr.py`: executable entry point
- `reachhr/cli.py`: arguments, validation, and orchestration
- `reachhr/browser.py`: Chrome setup and login detection
- `reachhr/linkedin.py`: recruiter discovery and invitation workflow
- `reachhr/targets.py`: company CSV parsing
- `reachhr/activity.py`: outreach history and duplicate prevention
- `reachhr/models.py`: shared data models and defaults
- `reachhr/logging_config.py`: console and file logging

Use conservative limits and review LinkedIn's current platform rules before
sending automated invitations.
