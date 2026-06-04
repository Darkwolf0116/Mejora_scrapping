.PHONY: help scrape run-valle-lili run-valle-lili-test clean status venv

help:
	@echo Available targets:
	@echo   make scrape              - Run async scraping script (uses Scrapling fetchers)
	@echo   make run-valle-lili      - Scrape completo de valledellili.org (~2500 URLs)
	@echo   make run-valle-lili-test - Prueba rapida (50 URLs)
	@echo   make clean               - Remove all scraped output
	@echo   make status              - Show scraping progress
	@echo   make venv                - Set up virtual environment

scrape:
	uv run --extra fetchers python scripts/scrape_valledellili.py

run-valle-lili:
	uv run --extra valle_lili python -m scrapling.valle_lili --resume --workers 10 --output output/valle_lili

run-valle-lili-test:
	uv run --extra valle_lili python -m scrapling.valle_lili --limit 50 --workers 5 --output output/valle_lili_test

clean:
	if exist output\valledellili ( rmdir /s /q output\valledellili & echo Cleaned. ) else ( echo Nothing to clean. )
	if exist output\valle_lili ( rmdir /s /q output\valle_lili & echo Cleaned valle_lili. ) else ( echo Nothing to clean. )

status:
	powershell -Command "if (Test-Path 'output/valledellili/checkpoint.json') { $$d = Get-Content 'output/valledellili/checkpoint.json' | ConvertFrom-Json; Write-Host ('Progress: ' + $$d.completed.Count + '/' + $$d.total + ' completed, ' + $$d.failed.Count + ' failed'); Get-ChildItem 'output/valledellili' -Directory | ForEach-Object { $$c = @(Get-ChildItem $$_.FullName -Filter '*.md' -File).Count; Write-Host ('  ' + $$_.Name + ': ' + $$c + ' files') } } else { Write-Host 'No checkpoint found' }"

venv:
	uv sync --all-extras
