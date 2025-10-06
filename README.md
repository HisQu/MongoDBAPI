# MongoDBAPI

> **:information_source: Note:**  
> This README.md is a **template**.  
> All sections and texts written in square brackets (e.g., `[your text here]`) are placeholders.  
> Please replace them with your project-specific information before publishing or sharing this repository.  
><br/>
> You can follow these steps for completing this setup:
> - [x] Replace the title (above this hint)
> - [x] Replace all URLs and repo titles 
> - [ ] Write a `quicksetup.bat` or `quick_setup.py` that executes your application for developers
> - [x] Add instructions how to use the application
> - [x] Add prerequisites and installation instructions
> - [x] Add instructions how to contribute to development
> - [x] Keep linking to the coding-practices (see below)
> AND never stop to continue your documentation in [2. About this Assistant](#2-about-this-assistant)  
> Note: The table of contents will be generated automatically! Do not touch it!
> <br/>

## Table of content

<!-- toc -->

- [Dev-Hints:](#dev-hints)
- [About [this repository]:](#about-this-repository)
- [Usage](#usage)
- [Installing Instructions](#installing-instructions)
  * [Prerequesites](#prerequesites)
  * [Step by Step:](#step-by-step)

<!-- tocstop -->

<!-- /toc -->
<br/>

## Dev-Hints:
- Dev. to User: If you encounter bugs or have suggestions for improvement, please open a new issue in the "Issues" tab of this GitHub repository.
- Dev. to Dev.: This project is built entirely with asyncio. All data access functions are async and must be awaited. The data layer modules (`RG_raw.py`, `annotated.py`, `ontologies.py`) follow a consistent CRUD pattern, making them predictable and easy to extend.

## About [this repository]:
[This repository] is a component of the research data infrastructure "Historische Quellen" (abbreviated as 'HisQu'). It serves as a collaborative initiative aimed at fostering the systematic organization, analysis, and accessibility of historical sources.  
For more detailed information about the goals, scope, and participating institutions, please visit the official website at [https://hisqu.de/](https://hisqu.de/).  
This repository contains an asynchronous backend toolkit for managing semantic annotations and ontologies for historical documents (Regesten). It provides a robust, async-first data access layer for a digital humanities application. It allows users to be registered and authenticated, and then create rich, structured data (annotations and OWL-style ontologies) linked to a primary corpus of historical texts.

## Usage
This project is a library, so it's meant to be imported into another application (like a web server). There isn't a single executable to run. Instead, you use the functions provided by the different modules.

When using this repository, please remember:
- API keys must be managed securely → see [API Key Guidelines]([../UsingAPIKeys/](https://github.com/HisQu/.github-private/tree/main/coding-practices/UsingAPIKeys))  
- Sensitive configs should be placed in `.env` files → see [DotEnv Usage]([../DotEnv/](https://github.com/HisQu/.github-private/tree/main/coding-practices/DotEnv))  

## Installing Instructions

### Prerequesites
- [Python](https://wiki.python.org/moin/BeginnersGuide/Download) (e.g., from 3.10.1 upwards – see [Python version guide](https://devguide.python.org/versions/))  
- [Git](https://git-scm.com/)  
- A running MongoDB instance that is accessible from your machine.

### Step by Step:
1. Clone this repository to your local device.  
   **Alternatively:** If you don't have Git installed, download the project as a .zip file and extract all data into a folder.
   ```
   git clone https://github.com/HisQu/MongoDBAPI.git
   cd MongoDBAPI
   ```
2. [Create and activate a virtual environment](https://github.com/HisQu/.github-private/tree/main/coding-practices/PythonVENV) in your project folder.
   ```
   # Create the virtual environment
   python -m venv venv
   # Activate it (on macOS/Linux)
   source venv/bin/activate
   # Or on Windows
   \venv\Scripts\activate
   ```
3. Initialize your submodules (if any).  
   ```
   git submodule update --init --recursive
   ```
4. Install all required python packages. This project uses a `pyproject.toml` file to manage dependencies. You can install everything by running `pip` in the project root:
   ```
   pip install -e .
   ```
   The `-e` flag installs the package in "editable" mode, which is great for development.
5. Set up your [``.env file``](https://github.com/HisQu/.github-private/tree/main/coding-practices/DotEnv) with the necessary Environmental Variables. Never commit .env files → always protect them with .gitignore
6. Ensure your MongoDB server is running and that the MONGO_URI in your .env file is correct.

**Development**
- Follow the guidelines for Template Repositories when creating new projects.
- Always commit with an up-to-date [``requirements.txt``](https://github.com/HisQu/.github-private/tree/main/coding-practices/PythonRequirementsText).
- Protect secrets and credentials with [``.env``](https://github.com/HisQu/.github-private/tree/main/coding-practices/DotEnv) + [.gitignore](https://github.com/HisQu/.github-private/tree/main/coding-practices/GitIgnore).
- for further informations look out the [coding pracices](https://github.com/HisQu/.github-private/tree/main/coding-practices)

**Repository Standards**
Every repository created from this template should contain:
- [.gitignore](https://github.com/HisQu/.github-private/tree/main/coding-practices/GitIgnore)
- [requirements.txt](https://github.com/HisQu/.github-private/tree/main/coding-practices/PythonRequirementsText)
- [.env.example](https://github.com/HisQu/.github-private/tree/main/coding-practices/DotEnv)
- [CONTRIBUTING.md](https://github.com/HisQu/.github-private/tree/main/coding-practices/CONTRIBUTING) (optional)
- [quick_setup.py or quicksetup.bat or similiar](https://github.com/HisQu/.github-private/tree/main/coding-practices/QuickstartSetup)


