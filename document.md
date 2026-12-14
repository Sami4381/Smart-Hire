**SmartHire: AI-Powered Resume Screening and Interview Preparation System**

**Documentation (First Deliverable)**

**Version 1.0**

**![](data:image/png;base64...)**

**Group Id: F26PROJECT01EA3**

**Supervisor Name: Noureen Hameed**

**Revision History**

|  |  |  |  |
| --- | --- | --- | --- |
| **Date (dd/mm/yyyy)** | **Version** | **Description** | **Author** |
| 02/11/2026 | 1.0 | Introduction of the project | BC230214381 |
|  |  |  |  |
|  |  |  |  |
|  |  |  |  |

**<u>Table of Contents</u>**

1. [Introduction of Document](#_Introduction_of_Document)
2. [Scope of the Project](#_Scope_of_the)
3. [Functional Requirements Non-Functional Requirements](#_Functional_Requirements_Non-Functio)
4. [Use Case Diagram](#_Use_Case_Diagram)
5. [Work Plan](#_Work_Plan)
6. [Entity Relationship Diagram (ERD)](#_Entity_Relationship_Diagram)
7. [Database Design](#_Database_Design)
8. [Interface Design](#_Interface_Design)

# Introduction of Document

Hiring teams in small companies, placement offices and student societies lose days to the first round of resume screening, and the results depend on who reads which resume on which day **SmartHire** replaces that step with a consistent explainable pipeline, applicants submit PDF or DOCX resumes against a posted role, a generative AI service extracts each candidate’s skills, education and experience, scores the match against the job requirements and records a written justification, and recruiters work from a ranked shortlist. The same pipeline produces tailored interview questions, resume feedback for applicants and automated status emails.

This document is the analysis and design baseline for that system. It fixes what will be build, how the data and interfaces are structured and how delivery is scheduled; development, testing, and the final report are measured against it. Its contents are:

* **Scope of the project:** what the system will do, who will use it and what is kept outside the project.
* **Functional and non-functional requirements:** the services the system must provide and the quality attributes (performance, security, usability, reliability and cost) it must meet.
* **Use case diagram:** the actors (Applicant, Recruiter, AI Service, Scheduler) and how they interact with the system.
* **Work plan:** a Gantt chart that divides the project into tasks with start and end dates.
* **Entity Relationship Diagram (ERD):** the main entities of the system and the relationships between them.
* **Database design:** the tables, columns, data types, primary keys and foreign keys of the SQLite database.
* **Interface design:** the main screens of the application as they are visualized at this stage.

**Purpose and Benefits of this Phase**

Requirements and design come before implementation because decisions are cheapest to change while they are still on paper. This phase converts the project idea into agreed, testable requirements and a concrete design, so that implementation begins from a settled specification rather than assumptions. It gives the project:

* **Shared understanding:** the project team and the supervisor agree on exactly what will be built, which prevents scope disputes later.
* **Early error detection:** a flawed requirement or design decision costs far less to correct here than after it has been implemented.
* **Better planning and tracking:** the work plan breaks the project into small tasks with deadlines, so progress can be measured and the project can be finished within one semester.
* **Blueprint for development:** the use case diagram, ERD and database design guide the coding directly; for example, the database can be created straight from the design.
* **Basis for testing:** every functional requirement becomes one or more test cases in the testing phase.
* **Controlled scope:** a written scope prevents unplanned features from being added, which keeps the project small and achievable.

# Scope of the Project

SmartHire is delivered as a single Flask web application with one SQLite database and one generative AI API (Google Gemini free tier, with Groq as a free fallback). It covers the full path from a posted job to a ranked, explained shortlist and stops at the recruiter's decision: the system recommends, the recruiter decides. The scope is deliberately limited so that the whole system can be built, tested and documented within one semester.

**In Scope**

* **User management:** registration, login and logout with two roles - Recruiter and Applicant.
* **Job management:** recruiters create, edit, close and delete job postings with title, description, required skills and minimum experience.
* **Online applications:** applicants browse open jobs and apply by uploading a resume in PDF or DOCX format.
* **Resume processing:** automatic text extraction (PyMuPDF and python-docx) and AI parsing into structured fields (name, contact, skills, education, experience and projects).
* **AI matching:** a match score from 0 to 100 for every applicant with an explanation of strengths and missing skills.
* **Ranking and shortlisting:** a ranked applicant list per job with filters (score, skill, experience) and actions to shortlist, reject or put applicants on hold.
* **Interview preparation:** AI-generated technical and behavioral interview questions for shortlisted applicants.
* **Resume feedback:** AI suggestions that help an applicant improve the resume for a selected job.
* **Automation:** status emails (application received, shortlisted, rejected) and a daily summary email for recruiters using APScheduler and Gmail SMTP.
* **Reports and dashboard:** export of the ranked list as CSV or PDF, and statistics such as applications per job, average match score and most common skills.

**Out of Scope**

* Scheduling or conducting online/video interviews.
* Payments, subscriptions or paid plans.
* Native Android/iOS applications (the web interface will be responsive instead).
* Integration with external job portals such as LinkedIn or Rozee.pk.
* Training a custom machine learning model - the system uses existing free AI APIs.
* Final hiring decisions - the AI only assists; the recruiter always makes the final decision.

**Users, Constraints and Tools**

**Users:** Recruiters (HR staff, placement officers, society organizers) and Applicants (students and job seekers). **External systems:** the AI service (Gemini / Groq, or Ollama offline) and the Gmail SMTP email service.

**Constraints:** every tool and service must be free for students; the project must be completed within one semester; free-tier API rate limits must be handled by retrying or switching to the fallback API.

**Tools and technologies:** Python with Flask (back end); HTML, CSS, Bootstrap and JavaScript (front end); Google Gemini API free tier with Groq API as fallback and Ollama for offline use (AI); PyMuPDF and python-docx (resume parsing); SQLite (database); APScheduler and Gmail SMTP (automation); ReportLab and the CSV module (reports); Git and GitHub (version control); VS Code (IDE); PythonAnywhere or Render free tier (optional hosting).

# Functional Requirements Non-Functional Requirements

**Functional Requirements**

The system shall provide the following functions:

| **ID** | **Module** | **Requirement** |
| --- | --- | --- |
| FR-01 | User Management | The system shall allow users to register, log in and log out securely, with two roles: Recruiter and Applicant. |
| FR-02 | Job Management | The system shall allow a recruiter to create, edit, close and delete job postings with title, description, required skills and minimum experience. |
| FR-03 | Job Application | The system shall allow applicants to browse open jobs and apply by uploading a resume in PDF or DOCX format. |
| FR-04 | Text Extraction | The system shall extract text from uploaded resumes automatically. |
| FR-05 | AI Resume Parsing | The system shall use the AI API to parse each resume into structured fields (name, contact, skills, education, experience, projects). |
| FR-06 | AI Match Scoring | The system shall compare each resume with the job description and assign a match score from 0 to 100 with a short explanation of strengths and missing skills. |
| FR-07 | Ranking and Filters | The system shall display a ranked list of applicants for each job, with filters by score, skill and experience. |
| FR-08 | Applicant Status | The system shall allow a recruiter to shortlist, reject or put applicants on hold, and allow applicants to view the status of their applications. |
| FR-09 | Interview Questions | The system shall generate tailored interview questions (technical and behavioral) for each shortlisted applicant. |
| FR-10 | Resume Feedback | The system shall give applicants AI feedback on how to improve their resume for the selected job. |
| FR-11 | Email Notifications | The system shall send automated emails to applicants when their application is received, shortlisted or rejected. |
| FR-12 | Daily Summary | The system shall send recruiters a daily email summary of new applications using a scheduled job. |
| FR-13 | Reports | The system shall allow recruiters to export the ranked applicant list as a CSV or PDF report. |
| FR-14 | Dashboard | The system shall show a dashboard with statistics such as applications per job, average match score and most common skills. |
| FR-15 | Validation and Error Handling | The system shall validate file type and size, and handle API errors or free-tier rate limits by retrying or switching to the fallback API. |

**Non-Functional Requirements**

The system shall meet the following quality requirements:

| **ID** | **Category** | **Requirement** |
| --- | --- | --- |
| NFR-01 | Performance | Normal pages shall load within 3 seconds. Analysis of one resume (text extraction, AI parsing and scoring) shall finish within about 20 seconds, and bulk analysis shall run in the background so that the interface is not blocked. |
| NFR-02 | Security | Passwords shall be stored as salted hashes. Pages shall be protected by role-based access. API keys and email passwords shall be kept in environment variables, not in source code. Queries shall be parameterized (against SQL injection) and forms shall use CSRF tokens. |
| NFR-03 | Privacy | A resume shall be visible only to its owner and to the recruiter of the job applied for. Only the resume text needed for analysis shall be sent to the AI API, and applicants shall be able to delete their account and resumes. |
| NFR-04 | Usability | The interface shall be simple, consistent and responsive (Bootstrap), usable on desktop and mobile browsers, with clear success and error messages. Main tasks shall need no more than three clicks. |
| NFR-05 | Reliability | If the Gemini API fails or reaches its free-tier limit, the system shall retry and then switch to Groq. No application shall be lost; failed analyses shall be saved as pending and retried later. |
| NFR-06 | Fairness and Transparency | Every AI score shall come with a written justification. Prompts shall ask the AI to ignore personal details such as name, gender and age, and the final decision shall always be made by the recruiter. |
| NFR-07 | Scalability | The system shall handle at least 500 applications per job and 50 users at the same time. The data layer shall allow easy migration from SQLite to MySQL or PostgreSQL. |
| NFR-08 | Maintainability | Code shall be organized into Flask blueprints (authentication, jobs, applications, AI, reports), documented with comments and a README, and version controlled with Git and GitHub. |
| NFR-09 | Portability and Compatibility | The application shall run on Windows and Linux with Python 3.10 or later, work in current versions of Chrome, Edge and Firefox, and be deployable on PythonAnywhere or Render free tier. |
| NFR-10 | Cost | Only free tools and free-tier services shall be used. |

# Use Case Diagram

![](data:image/png;base64...)

*Figure 1: Use Case Diagram of SmartHire*

**Actors**

* **Applicant:** registers, logs in, browses open jobs, applies by uploading a resume, views application status and views AI feedback on the resume.
* **Recruiter:** registers, logs in, manages job postings, views the ranked applicant list, shortlists / rejects / holds applicants, generates interview questions, exports reports and views dashboard statistics.
* **AI Service (Gemini / Groq API):** secondary actor that parses resume, calculates match scores, generates interview questions and writes resume feedback.
* **Scheduler (APScheduler):** time-based actor that triggers the daily summary email to recruiters.

**Include relationships:** "Apply for Job" always includes Upload Resume, Parse Resume with AI, Calculate Match Score and Send Email Notification (application received). "Shortlist / Reject / Hold Applicant" includes Send Email Notification so the applicant is informed of the new status.

# Work Plan

![](data:image/png;base64...)

*Figure 2: Work Plan (Gantt Chart) of SmartHire, 12 October 2026 to 07 February 2027*

**Key milestones:** submission of this documentation (first deliverable) by 15 November 2026; core AI screening module (parsing, scoring and ranking) complete by 29 December 2026; all features complete by 17 January 2027; testing and deployment by 27 January 2027; final report and presentation by 07 February 2027.

# Entity Relationship Diagram (ERD)

![](data:image/png;base64...)

*Figure 3: Entity Relationship Diagram (ERD) of SmartHire*

**Relationships:** A User (recruiter) posts many Jobs; a User (applicant) uploads many Resumes and submits many Applications; a Job receives many Applications and a Resume is used in many Applications; each Application has many Interview Questions and gets one Resume Feedback; a User receives many Email Logs. Job and Skill, and Resume and Skill, are many-to-many relationships (a job requires many skills and a skill is required by many jobs).

# Database Design

![](data:image/png;base64...)

*Figure 4: Database Design Diagram (SQLite) of SmartHire*

**Notes:** the two many-to-many relationships of the ERD are implemented with the junction tables JOB\_SKILLS and RESUME\_SKILLS, whose composite primary keys are also foreign keys. USERS.email and SKILLS.skill\_name are unique. RESUME\_FEEDBACK.application\_id is unique, giving a one-to-one link with APPLICATIONS. EMAIL\_LOGS.application\_id may be NULL because the daily summary email is not linked to a single application. The status columns hold fixed values (job: Open / Closed; application: Pending / Shortlisted / Rejected / On Hold), and APPLICATIONS.ai\_provider records which AI service produced the score.

# Interface Design

The following screens show the main interfaces of SmartHire as they are visualized at this stage. They may be refined in the final report and presentation after actual development.

![](data:image/png;base64...)

*Figure 5: Login / Register screen – users sign in or create an account as a Recruiter or an Applicant*

![](data:image/png;base64...)

*Figure 6: Applicant – job details, resume upload and AI resume feedback with match score, matched and missing skills*

![](data:image/png;base64...)

*Figure 7: Recruiter – ranked applicants with statistics, filters, shortlist / reject / hold actions and CSV / PDF export*

![](data:image/png;base64...)

*Figure 8: Recruiter - candidate AI analysis (parsed resume, score justification) and tailored interview questions*
