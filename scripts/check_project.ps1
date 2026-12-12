$ErrorActionPreference = "Stop"

python manage.py check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python manage.py makemigrations --check --dry-run
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python manage.py test
exit $LASTEXITCODE
