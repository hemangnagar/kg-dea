# Demo scenarios

Eight short stories to test and present the workbench. Each one uses a different part of the system and every name, date and count below was checked against the published corpus. Run them in order the first time; after that, pick the ones that fit the audience.

Site: https://knowledgegraph1.eastus.cloudapp.azure.com/ · user `demo`. Set the header to **Developer view** when you want citations and raw data on screen, **Analyst view** when you want prose only. Persona **Law Enforcement Sensitive (LES)** unless a step says otherwise. All names are fictional; only the geography is real.

Handling labels: the workbench runs in an unclassified environment and shows two access levels, **LES** (Law Enforcement Sensitive) and **CUI** (Controlled Unclassified Information), plus **U** for paragraphs with no caveat. The **Access** selector in the header switches between a user with LES access and one with CUI only.

---

## 1. Succession at the top

**What it shows:** time-aware answers, the same question answered differently per year, and the persona filter.

1. Workspace, Developer view. Ask **Who led Bruma del Cobre in 2012?** The brief names Rogelio Anzures Tapia, the founder, known on the docks as El Portuario.
2. Ask **Who led Bruma del Cobre in 2018?** Now it is Damián Olivares Rendón, who took over when Anzures was arrested in Operation Marea Baja on 2014-08-02. The brief notes that cables disagree on the exact start date; that disagreement is planted on purpose and the graph keeps every version with its citation.
3. Ask **Who led Bruma del Cobre in 2021?** Exactly one relationship: Yesenia Anzures Ibarra, from 2020-02-27, the day Olivares was killed. Three Treasury citations, all LES.
4. Switch the persona to **Controlled Unclassified (CUI)**. The same question returns nothing, and the stats drop from 1,070 entities to 784. Her leadership exists only in LES paragraphs.
5. Switch back. Click **Investigate** in the left menu, ask the 2021 question again, and click **Timeline** on the right panel to see the three leadership windows end to end.

Say: "Leadership is a window, not a fact. The question names a year and the graph finds the window that contains it."

## 2. Follow the money

**What it shows:** two-hop reasoning, nominee ownership, sanctions, and the raw-data buttons.

1. Workspace. Ask **Which companies connect to Bruma del Cobre?** Twenty-four relationships: eight companies tied to the organization through sanctions designations, shipments, seizures and payments. No cable states "company X is connected to Bruma del Cobre"; the graph walked organization to event to company.
2. Click **Source cables (66)**: the cables behind the text, each with a link to its PUBS XML. Click **Graph facts (24)** to see the raw relationships. Click **Call records**: the 300 most recent calls among the people behind these companies.
3. Ask **Who owns Transportes Cerro Pardo?** Three relationships: Saúl Berumen Ledesma, called El Notario, is the real owner; Carolina Medrano Siller is the registered nominee, and the cables disagree on the dates. Say: "Owner and front are two different edges, and the brief says which is which."
4. Switch to **Controlled Unclassified (CUI)** and ask it again: nothing. Ownership structure is LES-only reporting.

## 3. Call records: numbers first, people only where reporting says so

**What it shows:** partner data from a second agency, and how a number gets tied to a person. A call record has two numbers, a time and a duration. It has no names. The workbench attributes a number to a person only when a cable reports that person using it, and shows the cable.

1. LES access, Workspace, Developer view. Ask **Who did Yesenia Anzures Ibarra call in 2022?** Twenty-four relationships from FBI call records marked LES. Twenty-one are person to person; three involve "the number DEMO-TEL-…, which no reporting ties to a person". Nicanor Abundis Fregoso is her most frequent contact.
2. Click **Call records (55)** and open any row. Under each number the record shows either the person and the reason, for example "Attributed by reporting: [DEA-005026-IIR-24 §2] reported this person using the number on 2024-02-25, 364 days before the call", or "unattributed: no cable reports who was using this number at the time". Click the bracketed cable: it is a telephone-attribution report, written like the rest of the corpus, with the sentence that names the number highlighted.
3. The same number, two people. Open **Cypher console** and click **Who was reported using a number**. DEMO-TEL-00057 was reported in Fermín Loera Arriaga's hands from 2012-09-13 through 2013, and in Fabiola Magallanes Ornelas's on 2015-07-12. A call on that number in 2012 is attributed to him, one in 2016 to her, and one in 2014 to him still, because nobody had yet reported the change. That last case is the honest error.
4. Open **Extraction scorecard** and scroll to **Partner data**. 14,000 records between 180 known numbers. Reporting covers 152 of the 180. It attributes 77 percent of the parties, and 96.6 percent of those attributions are right. Every one of the 683 wrong ones is a number that had changed hands before the new user was reported. Half the records become person to person, 41 percent person to number, 8 percent stay number to number.
5. Ask **Who led Bruma del Cobre in 2021?** and click the first citation, a Treasury cable. Above the paragraphs an amber box reads: 3 calls between Yesenia Anzures Ibarra and Nicanor Abundis Fregoso between 2022-05-05 and 2022-05-13, the week before the event the cable reports. Say: "Nobody read the spreadsheet against the cable. The graph did."
6. Switch to **Controlled Unclassified (CUI)**: the call question returns nothing and the amber box is gone. Partner call records and the reporting that attributes them are LES.

Say: "The call data gives us numbers, not names. A name appears only where an agency reported who was using that number, and you can open the report. Where nobody reported, the graph keeps the number as a number. We measured how often the attribution is right, and where it goes wrong."

## 4. Crossing from one organization's graph into another

**What it shows:** each organization is its own sub-graph, and the search follows a relationship across the boundary.

1. LES access, Workspace. Ask **Who did Benito Sarabia Olguín call in 2016?** The strip above the brief reads "Graphs touched: Círculo del Valle Quieto, Pacto del Faro Gris" and "Hops across": eight calls from Pacto del Faro Gris into Círculo del Valle Quieto and seven the other way. The last paragraph, "Across organizations", explains the hop with an example call.
2. Ask **Who did Lorena Mijares Ocampo call in 2016?** The same boundary from the other side. Some of her calls go to numbers no reporting has attributed; those stay numbers and belong to no organization's graph until someone reports on them.
3. Ask **What happened in Reynosa in 2020?** Six relationships, and the strip shows the two organizations meeting at one event, with hops via "linked to" and "participated in".
4. Open **Graph explorer**, set **Color by** to **organization**, type **Lorena Mijares Ocampo** in Center, choose **Calls**, and set Hops to 2. Orange nodes are her organization, blue are the other; the dashed call edges cross between them. Hover any edge for its dates and citations.

Say: "Two organizations, two graphs. The question started in one, a call record crossed into the other, and the search kept going there. Every hop is listed."

## 5. The same nickname, two people

**What it shows:** alias resolution, deliberate traps, and the analyst teaching the graph a new name.

1. Workspace. Ask **Who is El Relojero?** The graph refuses to guess: it offers Fermín Loera Arriaga and Rubén Montes Galindo. Pick Loera: his relationships appear, including his move from one organization to another with dated membership windows.
2. Ask **Who is El Portuario?** Also two people, Rogelio Anzures Tapia and Damián Olivares Rendón: the nickname was inherited when the first boss fell. Ask **Who is La Doctora?** One person, Yesenia Anzures Ibarra, resolved immediately because the alias is unique.
3. Click her name in the "In this answer" row under the brief. The entity card shows her organization's graph, her three published aliases, and a box for a new one. Type **The Doctor** and click **Add alias**.
4. Ask **Who did The Doctor call in 2022?** It resolves. Say: "An analyst can teach the graph a name from a partner file or a wiretap, and it works everywhere at once: questions, the explorer, the typeahead."
5. Add **The Doctor** to a second person from their card, then ask the question again: the graph now asks which one, exactly as with the published nicknames. Remove both with the × to leave the graph as you found it.

## 6. Plazas change hands

**What it shows:** control windows over 17 years and the explorer's year filters.

1. Workspace. Ask **Who controlled the Nogales crossing?** The brief gives the four windows: Red del Horizonte Azul until 2013-06-11, Bruma del Cobre under the accord until 2019-09-30, Red del Horizonte Azul again when the accord collapsed, and Bruma del Cobre since 2022-08-16 after a plaza boss defected.
2. Ask **Which corridors did Bruma del Cobre control?** Eighteen windows across Manzanillo, Lázaro Cárdenas, the Highway 15 Pacific route, Nogales, San Luis Río Colorado and Mexicali.
3. Graph explorer: Center **Bruma del Cobre**, preset **Structure**, From **2015** To **2018**, Draw. Only the corridors and people of that period remain. Change to From **2023**: the picture changes.
4. Hover the edge between Bruma del Cobre and Nogales crossing: the tooltip gives the window, the citation count and the agencies.

## 7. Re-marking a paragraph at runtime

**What it shows:** access follows the mark on the paragraph, and the graph re-filters immediately.

1. LES access, Developer view. Ask **Who led Bruma del Cobre in 2021?** and open the first citation chip.
2. On the highlighted paragraph, change the selector from **LES** to **CUI**. The paragraph gets a "re-marked at runtime" badge and the question re-runs.
3. Switch the persona to **Controlled Unclassified (CUI)**. The leadership answer now appears for this user, cited to that one paragraph.
4. Switch back, click **Re-marked paragraphs**, and click **Reset all to the published marks**. Say: "The corpus was never rewritten. Access is decided per paragraph, every time, from the mark it carries now."

## 8. Audit the machine

**What it shows:** nothing here is claimed without a number behind it.

1. Click **Extraction scorecard** (Developer view). Precision 94.5 percent, 100 percent excluding the planted contradictions, world recall 97.1 percent, planted-fact recall 99.9 percent. Below, the partner-data panel: how much of the call data reporting could attribute (77 percent of parties) and how often it was right (96.6 percent), against 87.8 percent for always trusting the first person ever reported.
2. Say the honest sentence: "These numbers describe a constrained setting. The planted facts are explicit sentences in the cables. On real, unconstrained prose the numbers will be lower, and measuring that is the next phase."
3. Graph explorer: the links under the canvas export the accessible graph as GraphML or Neo4j CSV, respecting the persona. Open a Source cable's **PUBS XML** link to show the document as ingested, handling marks and all.
4. **World bible**: six invented factions, 23 real places and routes, 53 named people. Anyone can check a name against the public record and find nothing.

## 9. Under the hood: Neo4j

**What it shows:** the graph lives in Neo4j, and a developer can ask it anything in Cypher.

1. Developer view, LES access. The left panel's status reads "Neo4j 5.x (community)". Click **Cypher console**.
2. Click **Leaders of an organization**: three rows, the same succession as scenario 1, with citation counts.
3. Click **Calls across organizations**: attributed call volumes between each pair of organization graphs, the aggregate behind scenario 4. Click **Calls by who could be attributed**: 7,162 person to person, about 4,200 between a person and a number, 622 number to number.
4. Click **Shortest path between two people**: Yesenia Anzures Ibarra → Fermín Loera Arriaga → Ramona Ruvalcaba Ponce → Lorena Mijares Ocampo, three hops across two organizations.
5. Type `MATCH (n) DETACH DELETE n` and run it: the server refuses, "Writing in read access mode not allowed".

Say: "Nodes are entities, and every relationship is one cited statement with its cable, paragraph and handling mark. The explorer and the question box run on the same store; this console is the raw view."

---

## Questions that will not work, and why

- Anything without an entity name, a place or a year: the engine is deterministic retrieval, not a chat model. "Why did the accord collapse?" returns nothing.
- Questions about agencies as subjects ("What did the DEA report?"): agencies are provenance, not nodes.
- Spelling a name differently from the world: add the spelling as an alias first (scenario 5).

## Resetting between demos

Re-marks: Workspace → **Re-marked paragraphs** → Reset. Aliases: open the entity card and remove with ×. Both leave the published corpus untouched; nothing else needs resetting.
