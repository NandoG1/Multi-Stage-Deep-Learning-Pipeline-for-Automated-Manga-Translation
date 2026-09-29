.PHONY: docs test help env deps clean lint test

help:
	@echo   env         create a development environment using virtualenv
	@echo   deps        install dependencies using pip

env:
	python -m pip install --upgrade pip
	python -m pip install virtualenv
	python -m venv env
	@echo Virtual environment created. Activate it using: env\Scripts\activate

deps:
	python -m pip install -r requirements.txt