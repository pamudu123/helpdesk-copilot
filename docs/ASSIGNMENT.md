# Candidate Assignment — Case Intelligence Chatbot

> Source: `Senior_Lead_AI_Engineer_Preliminary_Questions_and_Assignment.docx` (Senior Lead AI Engineer — AI, Cloud and Data Platforms). *Confidential.*

## Assignment Overview

**Aurelion Systems**, a fictional enterprise software company, runs on three systems of record. **Jira** tracks its engineering work, **SharePoint** keeps its documents, and **ServiceNow** is its customer ticketing platform. Together they hold more than three years of customer history, but today a support engineer has to search each one separately.

Your task is to design a **standalone chatbot** (its own application, not embedded in ServiceNow or Teams) where **a support engineer gives a case ID, or asks about any area or topic, and gets good insight** drawn from all three data sources. **You do not need to build anything:** your submission is a document with your design and writing.

We are not looking for a simple question-and-answer bot. **Think widely:** what could this data enable, who would use it, and what value would each capability bring? Then show us how you would design, build, deploy and maintain the chatbot.

## The Data Landscape

| System | Used for | What it contains | Planning assumption (3 years) |
|---|---|---|---|
| **ServiceNow** | Customer ticketing | Cases / incidents, customer and account details, priority, SLA data, assignment groups, comments and work notes, attachments, resolution notes, CSAT, CMDB items, knowledge articles | ~300,000 cases; ~1.5 million comments and work notes |
| **Jira** | Engineering and work tracking | Bugs, stories, epics, linked issues, comments, status history, labels, components, fix versions, sprints, attachments | ~150,000 issues |
| **SharePoint** | Document storage | Runbooks, solution designs, release notes, customer documents, statements of work, meeting notes, how-to guides, wiki pages (Word, PDF, PowerPoint, Excel) | ~80,000 documents |

These volumes are planning assumptions; state your own in the TSD if you disagree. Assume the data is messy: free text, inconsistent categories, duplicates, weak links between the systems, and some customer personal data.

## What We Want You To Do

1. **Think widely – use cases.** Identify at least five distinct capabilities or use cases these three data sources could support, serving different users (support engineers, L2 / L3 engineering, team leads, customer success, management). For each, give the purpose, user, how it is used, data sources used and the expected business value. Prioritise them and justify your ranking.
2. **Design the standalone chatbot in depth.** Describe what the chatbot tells an engineer who gives it a case ID, how it answers open questions about any area or topic, how it produces answers from Jira, SharePoint and ServiceNow, and how the conversation continues with follow-up questions.
3. **Write a Technical Solution Document (TSD) with architecture diagrams.** The structure and level of detail are yours to decide: add, remove or reorder sections as you see fit. It should show clearly how you would design, build, secure, deploy and maintain the solution, including how you would ingest and link three years of data from the three systems.
4. **Cover deployment and maintenance** so the solution stays accurate, secure, affordable and supportable after go-live.
5. **Present your solution** to the interview panel and defend your decisions.

## Ground Rules

- Depth of thinking and sound judgement matter more than document length.
- Azure is Aurelion Systems' primary cloud. Prefer managed services where sensible and justify any exceptions.
- You may use AI tools and external references to help, but you must be able to explain and defend every design choice, and cite what you rely on.
- Where requirements are ambiguous, decide and document your assumption.
