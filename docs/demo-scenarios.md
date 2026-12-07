# Demo scenarios

Nine short stories to test and present the workbench. Every step below was run in a browser against the live site on 2026-12-01, and the names, dates and counts are what the site returned.

Site: https://knowledgegraph1.eastus.cloudapp.azure.com/ · user `demo`. All names are fictional; only the geography is real.

## Before you start

1. **Set View to Developer view.** The site opens in Analyst view, which shows only the Workspace and the Graph explorer and hides citations and raw-data buttons. Most steps below need Developer view. Scenario 10 at the end is the Analyst-view version.
2. **Set Access to Unclassified//FOUO.** There are two access levels: **Unclassified//FOUO**, the higher level, for authorized users, and **Unclassified**. Steps say when to switch.
3. **Check for leftovers.** In the Workspace, click **Re-marked paragraphs**. If anything is listed, click **Reset all to the published marks**. Leftover re-marks change the answers in scenarios 1, 2 and 7.
4. **Brief wording varies.** The Workspace brief is written by a language model from the graph's facts, so its sentences differ from run to run. The facts, dates, counts and citations do not. Check those, not the phrasing.

Expected starting numbers on the Investigate page: 5,142 cables, 1,070 entities and 15,368 facts at Unclassified//FOUO; 5,142 cables, 784 entities and 2,256 facts at Unclassified.

---

## 1. Succession at the top

**What it shows:** time-aware answers, and the access filter.

1. Workspace. Ask **Who led Bruma del Cobre in 2012?** Label: "11 relationships · 13 cables". The brief names Rogelio Anzures Tapia, also known as El Portuario, leading from 2010-03-14 until 2014-08-02. It also says the cables disagree on his start date. That disagreement is planted on purpose and every version keeps its citation.
2. Ask **Who led Bruma del Cobre in 2018?** Label: "9 relationships · 11 cables". Now it is Damián Olivares Rendón, from August 2014 until 2020-02-27.
3. Ask **Who led Bruma del Cobre in 2021?** Label: "1 relationships · 3 cables · 42 call records". Yesenia Anzures Ibarra, from 2020-02-27 and still leading. The citations are three Treasury cables, all marked Unclassified//FOUO.
4. Switch Access to **Unclassified**. The same question now reads "No supported relationships were found" and the label says "Nothing accessible". Her leadership is stated only in Unclassified//FOUO paragraphs.
5. Switch back to **Unclassified//FOUO**. Click **Investigate**, ask the 2021 question again, and click **Timeline** on the right panel. It lists the organization's structural history in date order: members, the leadership of Olivares Rendón and then Anzures Ibarra, alliances, and corridor control up to the Nogales crossing in 2022.

Say: "Leadership is a window, not a fact. The question names a year and the graph finds the window that contains it."

## 2. Follow the money

**What it shows:** two-hop reasoning, owner versus front, and the raw data behind an answer.

1. Workspace. Ask **Which companies connect to Bruma del Cobre?** Label: "24 relationships · 66 cables · 300 call records". The brief names eight companies: Transportes Cerro Pardo, Cambios del Pacífico Norte, Hotel Marejada, Agroexportadora Luna Blanca, Frutas del Valle Hondo, Autotransportes Cumbre Clara, Autotransportes Manantial Pardo and Hospedaje Las Dunas. They connect through sanctions designations, shipments, seizures and payments. No cable says "company X is connected to Bruma del Cobre"; the graph walked from the organization to its events to the companies.
2. Click **Source cables (66)**: a table of the cables behind the text, each row opening the cable, each with a PUBS XML link.
3. Click **Graph facts (24)**: the raw relationships, of three kinds: supported, designated in, owns.
4. Click **Call records (300)**: the 300 most recent of 851 calls among the people behind these companies.
5. Ask **Who owns Transportes Cerro Pardo?** Label: "3 relationships · 5 cables · 4 call records". Saúl Berumen Ledesma, known as El Notario, is the owner. Carolina Medrano Siller, known as La Licenciada, is the registered owner fronting for him.
6. Switch Access to **Unclassified** and ask it again: "Nothing accessible". Ownership is Unclassified//FOUO reporting. Switch back.

Say: "Owner and front are two different relationships, and the brief says which is which."

## 3. Call records: numbers first, people only where reporting says so

**What it shows:** partner data from a second agency. A call record has two numbers, a time and a duration, and no names. The workbench ties a number to a person only when a cable reports that person using it, and it shows you the cable.

1. Workspace. Ask **Who did Yesenia Anzures Ibarra call in 2022?** Label: "24 relationships · 0 cables · 55 call records". Her most frequent contacts are Nicanor Abundis Fregoso and Gerardo Gamboa Nájera. The brief also mentions "the number DEMO-TEL-00011, which no reporting ties to a person".
2. Click **Call records (55)**. The 24 cited records come first. Open record **001497**: the calling number DEMO-TEL-00059 is attributed to Yesenia Anzures Ibarra because cable TREASURY-001927-IIR-22 reported her using it one day before the call. The called number DEMO-TEL-00149 is attributed to Nicanor Abundis Fregoso by cable HSI-005021-IIR-21, 435 days before the call.
3. Click the bracketed cable in that dialog. The cable opens with the sentence naming the number highlighted. HSI-005021-IIR-21 is one of 142 telephone-attribution reports written for this purpose.
4. Go back to **Call records** and open record **005595**. The calling number DEMO-TEL-00011 reads "unattributed: no cable reports who was using this number at the time, so it stays a number in the graph".
5. The same number, two people. Open **Cypher console** and click **Who was reported using a number**. Twelve rows: DEMO-TEL-00057 was reported in Fermín Loera Arriaga's hands eleven times between 2012-09-13 and 2013-12-05, and in Fabiola Magallanes Ornelas's once, on 2015-07-12. A call on that number in 2014 is still attributed to him, because nobody had yet reported the change. That is the honest error.
6. Open **Extraction scorecard** and scroll to **Partner data**. 14,000 records between 180 known numbers. Reporting covers 152 of the 180. It attributes 77 percent of the parties, and 96.6 percent of those attributions are right. 51 percent of records become person to person.
7. Workspace. Ask **Who led Bruma del Cobre in 2021?** and click the first citation, TREASURY-004933-IIR-22. Above the paragraphs an amber box reads: 3 calls between Yesenia Anzures Ibarra and Nicanor Abundis Fregoso from 2022-05-05 to 2022-05-13.
8. Switch Access to **Unclassified** and ask the call question from step 1: "Nothing accessible". Switch back.

Say: "The call data gives us numbers, not names. A name appears only where an agency reported who was using that number, and you can open the report. Where nobody reported, the graph keeps the number as a number. We measured how often the attribution is right, and where it goes wrong."

## 4. Crossing from one organization's graph into another

**What it shows:** each organization is its own sub-graph, and a search follows a relationship across the boundary.

1. Workspace. Ask **Who did Benito Sarabia Olguín call in 2016?** Label: "24 relationships · 0 cables · 122 call records". The strip above the brief reads "Graphs touched: Círculo del Valle Quieto, Pacto del Faro Gris". Under "Hops across" it lists eight calls from Pacto del Faro Gris into Círculo del Valle Quieto and seven the other way, with an example call for each. The brief ends with an "Across organizations" paragraph.
2. Ask **Who did Lorena Mijares Ocampo call in 2016?** Label: "24 relationships · 0 cables · 116 call records". The same boundary from the other side: one hop, her call to Benito Sarabia Olguín on 2016-12-09. Some of her calls go to numbers nobody has reported on, DEMO-TEL-00217 and DEMO-TEL-00107; those belong to no organization's graph.
3. Ask **What happened in Reynosa in 2020?** Label: "6 relationships · 6 cables · 3 call records". The event is the Defection of Joel Pedraza on 2020-01-10. The strip shows two hops from Pacto del Faro Gris into Círculo del Valle Quieto, one via "linked to" and one via "participated in".
4. Open **Graph explorer**. Set **Color by** to **organization**, type **Benito Sarabia Olguín** in Center and press Enter, then click **Calls**. Label: "41 nodes · 300 of 546 edges". Blue and orange nodes are the two organizations; grey nodes are unattributed phone numbers. Hover an edge between a blue and an orange node: the tooltip names both people, the date, the citation count and the agency. Click the edge: the Selection panel lists it with its FBI record chips.

Say: "Two organizations, two graphs. The question started in one, a call record crossed into the other, and the search kept going there. Every hop is listed."

## 5. The same nickname, two people

**What it shows:** alias resolution, the deliberate traps, and an analyst teaching the graph a new name.

1. Workspace. Ask **Who is El Relojero?** The graph refuses to guess and offers two buttons: "Fermín Loera Arriaga · Lázaro Cárdenas" and "Rubén Montes Galindo · Piedras Negras". Click the first. The brief describes him: member of Bruma del Cobre from 2010-06-01 until 2017-02-20, then leader of Los del Cedro Partido, owner of Minera Cerro del Águila.
2. Ask **Who is El Portuario?** Two people again: Rogelio Anzures Tapia and Damián Olivares Rendón. The nickname passed from one boss to the next.
3. Ask **Who is La Doctora?** One person, resolved at once: Yesenia Anzures Ibarra. The brief covers her leadership, the two companies she owned and her sanctions designations.
4. Ask **Who did La Jefa call in 2022?** "Nothing accessible". The graph does not know that name.
5. Ask **Who is La Doctora?** again, then click **Yesenia Anzures Ibarra** in the "In this answer" row under the brief. Her card shows the organization graph she belongs to and her aliases. Type **La Jefa** in the box and click **Add alias**.
6. Ask **Who did La Jefa call in 2022?** again. It now answers with the same 24 relationships as scenario 3.
7. Click **Nicanor Abundis Fregoso** in the "In this answer" row and add **La Jefa** to him too. His card now says "Shared with another entity: La Jefa". Ask the question a third time: the graph asks you to choose between the two people.
8. Clean up: open each card and click the × next to La Jefa.

Say: "An analyst can teach the graph a name from a partner file or a wiretap, and it works everywhere at once. If two people carry the same name, the graph asks which one instead of guessing."

Note: Yesenia Anzures Ibarra's card may also show aliases added in earlier demos, such as "The doctor". Those are kept on purpose.

## 6. Plazas change hands

**What it shows:** control over time, and the explorer's year filter.

1. Workspace. Ask **Who controlled the Nogales crossing?** Label: "4 relationships · 12 cables". Four windows: Red del Horizonte Azul from 2010-05-30 to 2013-06-11, Bruma del Cobre to 2019-09-30, Red del Horizonte Azul to 2022-08-16, and Bruma del Cobre since.
2. Ask **Which corridors did Bruma del Cobre control?** Label: "18 relationships · 34 cables". Six corridors: the Manzanillo and Lázaro Cárdenas port plazas, the Highway 15 Pacific route, and the Nogales, San Luis Río Colorado and Mexicali crossings.
3. Open **Graph explorer**. Set **Color by** to **kind**, click **Structure**, type **Bruma del Cobre** in Center, set From **2015** and To **2018**, and click **Draw**. Label: "27 nodes · 46 of 46 edges". Three corridors appear: Manzanillo port plaza, Nogales crossing and Highway 15 Pacific route.
4. Hover the edge to Nogales crossing. The tooltip reads "Bruma del Cobre controls Nogales crossing 2013-06-11 → 2019-09-30 · 35 citations".
5. Change From to **2023**, clear To, and click **Draw**. Label: "20 nodes · 31 of 31 edges". Now five corridors, with Mexicali and San Luis Río Colorado added. Clear the From box when you finish.

Say: "Plazas change hands. The same picture, filtered by year, shows who held what and when."

## 7. Re-marking a paragraph at runtime

**What it shows:** access is decided per paragraph, and the graph re-filters at once.

1. Workspace, Unclassified//FOUO access. Ask **Who led Bruma del Cobre in 2021?** and click the first citation chip.
2. In the cable, the highlighted paragraph has a small selector reading Unclassified//FOUO. Change it to **Unclassified**. A "re-marked at runtime" badge appears next to it. Close the cable.
3. Switch Access to **Unclassified**. The leadership answer now appears, with the label "1 relationships · 1 cables".
4. Switch back to **Unclassified//FOUO**. Click **Re-marked paragraphs**, then **Reset all to the published marks**.
5. Switch to **Unclassified** once more to confirm the answer is gone again, then back.

Say: "The corpus was never rewritten. Access is decided per paragraph, every time, from the mark it carries now."

## 8. Audit the machine

**What it shows:** every claim has a number or a document behind it.

1. Click **Extraction scorecard**. Four figures: precision 94.5 percent, 100.0 percent excluding the planted contradictions, world recall 97.1 percent, planted-fact recall 99.9 percent. Below them, the partner-data panel from scenario 3 and recall by relationship type.
2. Say the honest sentence: "These numbers describe a constrained setting. The planted facts are explicit sentences in the cables. On real, unconstrained prose the numbers will be lower, and measuring that is the next phase."
3. **Graph explorer**: under the canvas are three export links, GraphML, edges.csv and nodes.csv. They export the graph at the current access level.
4. Workspace: ask any question, click **Source cables**, and click a **PUBS XML** link to show the document as stored, with each paragraph marked Unclassified//FOUO or Unclassified.
5. **World bible**: six invented organizations, 23 corridors over 62 real places, 53 hand-authored people and 100 generated ones. Anyone can check a name against the public record and find nothing.

## 9. Under the hood: Neo4j

**What it shows:** the graph lives in Neo4j, and a developer can query it directly.

1. The bottom of the left panel reads "Neo4j 5.26.34 (community)". Click **Cypher console**. The notice gives the size: 1,253 nodes and 37,646 relationships.
2. Click **Leaders of an organization**: three rows, the succession from scenario 1 with citation counts of 324, 282 and 112.
3. Click **Calls across organizations**: ten rows. The top two are Círculo del Valle Quieto to Pacto del Faro Gris with 182 calls, and the reverse with 161. This is the aggregate behind scenario 4.
4. Click **Calls by who could be attributed**: 7,162 person to person, 2,129 number to person, 2,072 person to number, 622 number to number.
5. Click **Shortest path between two people**: one row, a three-hop path from Yesenia Anzures Ibarra to Lorena Mijares Ocampo across two organizations. The people in the middle can differ between runs when several paths are equally short.
6. Click **Owners and their fronts**: eleven companies, each with its owner, its nominee and the organization graph it belongs to.
7. Type `MATCH (n) DETACH DELETE n` and click Run. The server refuses: "Writing in read access mode not allowed".

Say: "Nodes are entities, and every relationship is one cited statement with its cable, paragraph and access mark. The explorer and the question box run on the same store; this console is the raw view."

## 10. The analyst's view

**What it shows:** what an end user sees, with none of the machinery.

1. Set View to **Analyst view**. The left menu shrinks to Workspace and Graph explorer. Citation chips and the raw-data buttons disappear.
2. Ask **Which companies connect to Bruma del Cobre?** The same brief as scenario 2, as plain paragraphs. The "Graphs touched" strip and the "In this answer" row remain.
3. Click the **Light** button in the header to switch to the light theme, and **Dark** to switch back.
4. Set View back to **Developer view** for the other scenarios.

---

## Questions that will not work, and why

- A question with no name, place or year in it, such as "Who is the most dangerous person?", returns "Nothing accessible". The engine retrieves from the graph; it does not reason freely.
- A question about an agency as the subject, such as "What did the DEA report?", returns nothing. Agencies are the source of statements, not entities in the graph.
- A call question with a name the graph does not know returns nothing. Add the name as an alias first, as in scenario 5.
- "Why" questions return the related events but not a reason. "Why did the accord collapse?" returns the events around the accords, including the collapse of the Saltillo and Hermosillo accords, and the brief repeats what the event descriptions say.

## Resetting between demos

- **Re-marks:** Workspace → **Re-marked paragraphs** → **Reset all to the published marks**.
- **Aliases:** open the entity's card and click the × next to each added alias.
- **Stale page:** if the site was updated while your tab was open, the page reloads itself. If anything looks wrong, press Ctrl+Shift+R.

None of these change the published corpus.
