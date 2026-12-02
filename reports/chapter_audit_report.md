# Electrochemistry chapter audit

Audited package: the eight generated lessons for NCERT Class 12 Chemistry, Chapter 2, Electrochemistry. Every `content.json` in that package records `generation_mode: source_structured`. The scientific review file for each topic says `APPROVED`. None of these lessons or pictures came from an OpenAI response.

`reports/chapter_audit_report.json` has the heading list, the introduction, the equation text, and the animation properties for each topic.

## Root cause

Two stages produced the whole chapter from the same local rules.

1. Lesson text was made by slicing PDF sentences into nine slots. The slicer did not know which lines were teaching and which were in-text questions or end-of-chapter exercises. On several pages the questions are printed before the next section heading, so they became the introduction and the substep headings. Sentences also ran across the section boundary, so 2.6 Batteries opens with the end of electrolysis and 2.8 Corrosion opens with the end of fuel cells.
2. Each topic was assigned one picture family (`galvanic`, `nernst`, `conductivity`, `electrolysis`, `battery`, `fuel`, or `corrosion`). Python then drew nine variations of that family. The only animation in 2.1 and 2.7 is an opacity change. No object travels. A dry cell, a mercury cell, and a lead storage battery therefore share one battery drawing. The storyboard’s `visual.family` is the same for all nine slots of a topic.

The local reviewer approved this output. It did not compare headings with exercise questions, and it did not require the picture to move.

The OpenAI path that replaced that generator still sent each page as one block, starting at the top. Page 11 of the PDF starts with in-text questions 2.4, 2.5, and 2.6, and only then prints the heading for Conductance. A model reading the page in that order can make the same mistake. Extraction now labels those lines before they are sent.

## Scorecard

| Topic | Introduction | Headings | Stays in its section | Equations | Nine different moving visuals |
| --- | --- | --- | --- | --- | --- |
| 2.1 Electrochemical Cells | Sentence fragment | Fragments of the printed paragraph | Starts in the right section | Cell reaction is present; charges are damaged | One galvanic family, opacity only |
| 2.2 Galvanic Cells | Usable opening sentence | Later headings are broken clauses, including “2 The standard hydrogen electrode” | Spills into the hydrogen electrode | Several half-reactions, including a leftover `¾` arrow | One galvanic family |
| 2.3 Nernst Equation | Opens on the electrode-potential table, which is the right idea | “2.3 Represent the cell in which the following” is an exercise prompt | Mixes the table, a numerical prompt, and equilibrium | Table fragments, not one clean Nernst relation | One Nernst card family |
| 2.4 Conductance of Electrolytic Solutions | “2.4 Calculate the potential of hydrogen electrode…” | 1.1 is that same question | Questions belong to the Nernst section | Conductivity relations are mixed with a nickel-silver cell | One conductivity family |
| 2.5 Electrolytic Cells and Electrolysis | “2.7 Why does the conductivity of a solution decrease with dilution?” | 1.1 is that question; 2.3 is “What is the mass of copper deposited” | Questions belong to conductance | Faraday relations are present but jumbled | One electrolysis family |
| 2.6 Batteries | Opens with the sulphuric-acid electrolysis note, then “2.10 If a current of 0.5 ampere…” | 1.2 is a Faraday question | The opening is the previous section | Battery equations are mixed with a dichromate exercise | One battery family for dry cell, mercury cell, and lead storage |
| 2.7 Fuel Cells | Opens with the nickel-cadmium cell, which is still section 2.6 | 1.1 is the nickel-cadmium sentence | First step is the previous section | Fuel-cell reaction is present later | One fuel-cell family, opacity only |
| 2.8 Corrosion | Opens with fuel-cell efficiency and thermal plants | 3.1 is “2.3 Depict the galvanic cell”; 3.2 and 3.3 are end-of-chapter numerical exercises | Closing steps are the Exercises section | Rusting equations are present, then buried | One corrosion family |

Nine SVG slots exist for every topic. They are not nine explanations. Across the chapter, zero of the 72 visuals move an object. The recorded animation property is opacity, sometimes with a second opacity or a small transform that does not change the scientific scene.

## Examples

- 2.4 introduction: “2.4 Calculate the potential of hydrogen electrode in contact with a solution whose pH is 10.”
- 2.5 first heading: “2.7 Why does the conductivity of a solution decrease with dilution?”
- 2.6 first heading: “For dilute sulphuric acid, reaction (2.38) is”, then a substep “What is the quantity of electricity in”.
- 2.8 substep 3.1: “2.3 Depict the galvanic cell in which”. Substep 3.3: “What mass of Ni is deposited at”.
- 2.1 headings are slices of one paragraph: “We had studied the construction and functioning”, “(2.1) to electrical energy and has an”, “2.2(b)] when, the reaction stops altogether and”.
- Every storyboard slot in 2.6 uses the family `battery`. The dry cell and the lead storage battery are not separate constructions.

## What the pipeline does on the next run

- PDF extraction keeps a page that mixes teaching and questions. It marks in-text questions, worked examples, and the Exercises section, and it carries that mark onto the next page until a real section heading.
- The chapter packet sent to OpenAI prints teaching text first and labels the questions as “do not use”.
- A lesson whose heading or introduction is an exercise question is sent back for correction instead of being saved.
- Each storyboard scene has to name its own objects and its own movement. A repeated scene is rejected.
- Each SVG call receives that substep’s explanation and storyboard. The picture must move an object. A layout that repeats an earlier substep is sent back. Python still does not draw a replacement.
- Each OpenAI call log now includes the response id, the model, the stage, the topic, the substep, token counts when the API returns them, and the status.

## Regeneration

This environment has no `OPENAI_API_KEY`, so these eight modules were not regenerated here. After you pull this fix, start the app again and generate the chapter. The new job should show `generation_mode: openai`, and `openai-calls.jsonl` in the job folder should contain a response id for the chapter analysis, each lesson, each storyboard, the review, and each of the 72 SVGs.
