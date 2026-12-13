# KI-Kennzeichnungsregeln – NICHT MEHR GÜLTIG

Stand 09.12.2026: KI-erstellte Inhalte müssen nicht mehr markiert bzw. zitiert werden.
Die folgenden Stellen wurden deshalb am 09.12.2026 aus den Portfolio-Ordnern unter
`Formulare für Abgaben/` herausgeschnitten und hier unverändert aufbewahrt.

Betroffene Ordner:
- `Formulare für Abgaben/Kristijan_Protfolio_26.11.2026/`
- `Formulare für Abgaben/Kristijan Protfolio_OLD/Kristijan Protfolio/`
- `Formulare für Abgaben/Moritz Beispiel/Moritz Beispiel Protfolio/`

Zeilennummern beziehen sich auf die Dateien vor der Änderung.

---

## 1. `literatur.bib` – Kopfkommentar „ZITIERREGELN“ (alle drei Ordner)

Zeile 7, nur das Wort „KI“ am Ende entfernt:

```
%  * ALLES zitieren: Literatur, Ideen/Input von Kolleg*innen, Bilder, Anleitungen, KI.
```

Zeilen 11–12, komplett entfernt:

```
%  * KI: System + ALLE Prompts (+ weitere Inputs). KI-umgeschriebener Text ist
%    vollständig als KI-generiert zu kennzeichnen und zu zitieren.
```

## 2. `literatur.bib` – Mustereintrag `VORLAGE-KI` (alle drei Ordner)

Komplett entfernt (26.11.2026: Z. 237–245, OLD: Z. 217–225, Moritz: Z. 126–134).
Der Eintrag wurde nirgends mit `\cite` verwendet.

```
% KI-Nutzung (Pflicht!): System + ALLE Prompts und weiteren Inputs
@Misc{VORLAGE-KI,
  author       = {{Anthropic}},
  title        = {Claude -- KI-Assistent, Modell \dots},
  howpublished = {https://claude.ai},
  date         = {2026-10-19},
  note         = {Verwendet f{\"u}r: \dots. Prompts: (1) "\dots" (2) "\dots". Weitere Inputs: \dots},
  keywords     = {KI},
}
```

## 3. `kapitel/checkliste.tex` (alle drei Ordner)

Am Ende des Punkts „Jede Übernahme zitiert: …“ entfernt (Kristijan: Z. 42, Moritz: Z. 37):

```
, \textbf{jede KI-Nutzung mit System und ALLEN Prompts}
```

## 4. `README.md`

Abschnitt „Was noch fehlt“, Satz entfernt (nur die beiden Kristijan-Ordner, Z. 31):

```
KI-formulierte Texte müssten laut Zitierregeln gekennzeichnet und zitiert werden.
```

Abschnitt zu `literatur.bib`, Muster „KI-Nutzung“ aus der Liste entfernt
(Kristijan: Z. 60, Moritz: Z. 34), weil der Eintrag `VORLAGE-KI` nicht mehr existiert:

```
  Gespräch/Peer-Feedback, fremder Vortrag, Laborjournal, **KI-Nutzung**).
```

---

## Nicht verändert

- Der Uni-Zitierleitfaden (Marti, „Wie mit … zitieren?“, 31.08.2026) in
  `Formale Vorschriften/Unterlagen zum Projektpraktikum-20261015/Zitieren/` (PDFs und ZIPs).
  Die KI-Absätze stehen dort im Abschnitt „1 Allgemeine Regeln“ und im Beispiel „KI-Content“,
  zusammen mit den allgemeinen Zitierregeln, die weiterhin gelten.
- Die schon vorhandenen KI-Zitate in den Einlagen 1 und 2 (Hinweis im Text, Einträge
  `Manevski2026KI…` in `literatur.bib`, Prompt-Anhänge) sowie die ZIP-Archive der Portfolios.
