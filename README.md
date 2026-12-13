# LearnLI Visual Generator

Internal tool that turns a CBSE Grade 6 to 12 Physics, Chemistry, Biology, Science, or Maths chapter PDF into a visual-learning package. Physics and Chemistry stay on three main steps with three substeps each. Turn off “Three sections, three steps each” for a biology lesson: four to eight sections, two to four steps in each, and at most twenty pictures, filled into the biology player.

The chapter title and the topic list come from the PDF. Nothing in the generator is hard-coded to Electrochemistry.

## Run it locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
npm --prefix frontend install
npm run dev
```

Open the app on port 3847. The Next.js server starts the FastAPI pipeline on port 8765 if it is not already running.

Generation calls the OpenAI API for the chapter analysis, the topics, each lesson, each storyboard, the scientific review, and every SVG. Set `OPENAI_API_KEY` in `frontend/.env` before you click Generate. If the key is missing, the job stops with an error. It does not draw a local substitute. A chapter that is already in the library is not extracted again: open the grade and subject, then generate a topic, download it, or re-run it. The PDF is read only the first time a chapter is added. A chapter larger than a few megabytes is sent in pieces, because the site host rejects one request that carries the whole file. That first read stops after the topic list. Selected topics run one at a time, and a topic that already has a lesson in the same job is left as it is. The job page shows input tokens, output tokens, the end-to-end time for each topic, and cost from `OPENAI_PRICE_SOL_*` and `OPENAI_PRICE_ASTRA_*` in `frontend/.env`. Extraction separates teaching text from in-text questions and the Exercises section, and a lesson that uses a question as its introduction is sent back for correction. Equations still have to match the extracted chapter. A restart drops an unfinished job; it is not resumed.

Chapter analysis and lesson content use `OPENAI_MODEL_ANALYSIS` and `OPENAI_MODEL_CONTENT` (default `gpt-6.2-sol`). Storyboards, scientific review, and SVG generation use `OPENAI_MODEL_STORYBOARD`, `OPENAI_MODEL_SCIENCE_REVIEW`, and `OPENAI_MODEL_SVG` (default `gpt-6.2-astra`) with `OPENAI_REASONING_EFFORT=low` when that model accepts a reasoning effort. The Batteries test endpoint always uses low so one topic can finish. Set the variable to `high` only when a slower, heavier pass is acceptable. Each of the nine substeps is a separate animated SVG, 680 by 420, and those nine requests are sent together. A GIF or embedded image is rejected and sent back for correction.

## What a finished job contains

```
LearnLI Visual Learning/Grade 12/Chemistry/Chapter 02 - Electrochemistry/
  chapter-analysis.json
  Visual Learning/{Topic}/
    lesson.html
    content.json
    storyboard.json
    visual-sequences.json
    science-review.json
    test-report.json
    screenshots/
```

The chapter ZIP is ready only when the progress bar reaches 100%.

## Template

`templates/template_og_equations_adaptive_layout.html` is the runtime. The generator replaces only `window.TOPIC_DICTIONARY` and `window.VISUAL_SEQUENCE_DATA`. The template file itself is not edited. Each main visual is an SVG with `viewBox="0 0 680 420"` and `visualZoom: 1`, so the template’s default crop does not cut the artwork. Motion uses the Web Animations API entries in `animations`, because the template rewrites CSS selectors and would break `@keyframes`.

`reference/02_Sources_and_Nature_of_Electromagnetic_Waves.html` is a finished lesson to compare against. It is not copied into generated output.

`sample-input/lech102.pdf` is the NCERT Class 12 Chemistry chapter used to exercise the pipeline.

## Deploy

The Next.js app can run on Vercel and the API on Railway. Set `BACKEND_URL` on the frontend and the same `INTERNAL_API_TOKEN` on both. `railway.toml` starts the API. This repository can also run as one process: `next start` launches the API beside it when `BACKEND_URL` is left at the local default and `VERCEL` is unset.

To keep a finished chapter after a Railway redeploy, run `supabase/schema.sql` and set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` on the API only. The library is split by syllabus: a board such as CBSE, ICSE, or a state board, then that board's grades from KG through Class 12, then the subjects and chapters for each grade. The current generator files its lessons under CBSE. Generation still runs when those two values are empty. After a chapter is saved, the home page starts the chosen topic from that analysis.

If the app is reachable by anyone, set `TEAM_ACCESS_PASSWORD` on the Next.js app. Paste `supabase/accounts.sql` into the Supabase SQL editor, then create each teammate from the Activity page, or set `AUTH_BOOTSTRAP_USERNAME` and `AUTH_BOOTSTRAP_PASSWORD` on the API so the first account is created on startup. Once any account exists, only those usernames and passwords can sign in. The header shows that name and Log out. Activity lists sign-ins, the jobs each person started, and the tokens those runs used. Set `AUTH_ACCOUNTS=1` on the Next.js app when you clear the shared password, so the sign-in page stays required. The password does not turn generation on or off. Generation needs `OPENAI_API_KEY`. Choose a private or team audience for a hosted copy. The API refuses non-loopback clients unless the internal token matches.

Browser checks need Playwright Chromium. If it is missing, that stage is skipped and the reason is stored on the job. The package can still be downloaded.
