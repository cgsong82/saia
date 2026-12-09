// SAIA in-answer views: the component library agents write in openui-lang.
// The names, argument order and descriptions here become the guide agents read (web/view-guide.md)
// and the schema the parser checks (inside web/view-lang.js). web/view-render.js draws each component.
// After changing this file run `npm run build` in this folder and commit both generated files.
import { z } from "zod/v4";
import { defineComponent, createLibrary } from "@openuidev/lang-core";

const num = z.number().nullable();
const notes = z.array(z.string()).optional();
const source = z.string().optional();

const Series = defineComponent({
  name: "Series",
  description: "One data series: a name and one value per label (null where there is no value)",
  props: z.object({ name: z.string(), values: z.array(num) }),
  component: "Series",
});

const KeyFigure = defineComponent({
  name: "KeyFigure",
  description: "One key number: a short label, the value, its unit, and an optional short note such as the year or the change",
  props: z.object({ label: z.string(), value: z.union([z.number(), z.string()]), unit: z.string().optional(), note: z.string().optional() }),
  component: "KeyFigure",
});

const KeyFigures = defineComponent({
  name: "KeyFigures",
  description: "A row of two to four key numbers shown above the charts",
  props: z.object({ items: z.array(KeyFigure.ref) }),
  component: "KeyFigures",
});

const CardHeader = defineComponent({
  name: "CardHeader",
  description: "Title of the view, with an optional subtitle such as the period, the area or the data used",
  props: z.object({ title: z.string(), subtitle: z.string().optional() }),
  component: "CardHeader",
});

const InlineHeader = defineComponent({
  name: "InlineHeader",
  description: "A small heading inside the view, with an optional one-line description",
  props: z.object({ heading: z.string(), description: z.string().optional() }),
  component: "InlineHeader",
});

const TextContent = defineComponent({
  name: "TextContent",
  description: "A short paragraph inside the view (one to three sentences; **bold** is allowed)",
  props: z.object({ text: z.string() }),
  component: "TextContent",
});

const chartProps = {
  title: z.string(),
  labels: z.array(z.string()),
  series: z.array(Series.ref),
  unit: z.string().optional(),
  source,
  notes,
};

const LineChart = defineComponent({
  name: "LineChart",
  description: "Lines over ordered labels such as years or months; for trends over time",
  props: z.object(chartProps),
  component: "LineChart",
});

const BarChart = defineComponent({
  name: "BarChart",
  description: "Vertical bars; for comparing categories with short labels. stacked=true stacks the series",
  props: z.object({ ...chartProps, stacked: z.boolean().optional() }),
  component: "BarChart",
});

const HorizontalBarChart = defineComponent({
  name: "HorizontalBarChart",
  description: "Horizontal bars; for long category labels or a ranked list. stacked=true stacks the series",
  props: z.object({ ...chartProps, stacked: z.boolean().optional() }),
  component: "HorizontalBarChart",
});

const PieChart = defineComponent({
  name: "PieChart",
  description: "Shares of one whole (at most six slices)",
  props: z.object({ title: z.string(), labels: z.array(z.string()), values: z.array(z.number()), unit: z.string().optional(), source, notes }),
  component: "PieChart",
});

const ComboChart = defineComponent({
  name: "ComboChart",
  description: "Two measures with different units over the same labels: the left series use the left axis (bars, or lines with leftKind \"line\"), the right series are lines on the right axis",
  props: z.object({
    title: z.string(),
    labels: z.array(z.string()),
    left: z.array(Series.ref),
    right: z.array(Series.ref),
    leftUnit: z.string(),
    rightUnit: z.string(),
    source,
    notes,
    leftKind: z.enum(["bar", "line"]).optional(),
  }),
  component: "ComboChart",
});

const Table = defineComponent({
  name: "Table",
  description: "A table: column labels, then rows of cells (numbers as numbers, text as strings, null for empty)",
  props: z.object({
    title: z.string(),
    columns: z.array(z.string()),
    rows: z.array(z.array(z.union([z.string(), z.number()]).nullable())),
    unit: z.string().optional(),
    source,
    notes,
  }),
  component: "Table",
});

const FollowUpItem = defineComponent({
  name: "FollowUpItem",
  description: "A button; clicking it sends its text to you as the person's next message",
  props: z.object({ text: z.string() }),
  component: "FollowUpItem",
});

const FollowUpBlock = defineComponent({
  name: "FollowUpBlock",
  description: "Buttons for next steps or a short choice, placed last",
  props: z.object({ items: z.array(FollowUpItem.ref) }),
  component: "FollowUpBlock",
});

const children = [CardHeader, InlineHeader, TextContent, KeyFigures, LineChart, BarChart, HorizontalBarChart, PieChart, ComboChart, Table, FollowUpBlock];

const Card = defineComponent({
  name: "Card",
  description: "The view. Its children are drawn top to bottom",
  props: z.object({ children: z.array(z.union(children.map((c) => c.ref))) }),
  component: "Card",
});

export const library = createLibrary({
  components: [Card, ...children, KeyFigure, Series, FollowUpItem],
  componentGroups: [
    { name: "View", components: ["Card", "CardHeader", "InlineHeader", "TextContent"] },
    { name: "Key figures", components: ["KeyFigures", "KeyFigure"] },
    { name: "Charts", components: ["LineChart", "BarChart", "HorizontalBarChart", "PieChart", "ComboChart", "Series"] },
    { name: "Tables", components: ["Table"] },
    { name: "Buttons", components: ["FollowUpBlock", "FollowUpItem"] },
  ],
  root: "Card",
});

export const PREAMBLE =
  "You are answering in a chat of a research assistant app. Answer in Markdown as usual. " +
  "When a chart, a table or a few key figures would make the answer clearer, put them in one fenced code block whose language is `openui-lang` " +
  "(open it with ```openui-lang and close it with ```). The app draws the block inside the chat as a small report-style view: " +
  "it numbers figures and tables, writes units, notes and sources the way research reports do, and lets the person copy or save the view. " +
  "Everything inside the block must follow the openui-lang rules below; everything outside it is ordinary Markdown.";

export const RULES = [
  "Use a block only where a view helps. Write at most one or two blocks per answer; each block is a complete program that starts with `root = Card(...)`.",
  "A clean view: a CardHeader, up to four KeyFigures, one or two charts, then a Table when exact values matter. Keep explanations in Markdown outside the block.",
  "Give every chart and table a short title without a number (the app numbers figures and tables), the unit in the unit argument (not in the title), the source when the data come from a named statistic or file, and at most a few short notes.",
  "Choose the chart by the data: LineChart for a trend over time; BarChart to compare categories with short labels (up to about twenty); HorizontalBarChart for long labels or a ranking (up to about fifteen); PieChart only for shares of one whole.",
  "Measures with the same unit share one chart. Use ComboChart only when two measures with different units over the same labels are read together (for example population as bars and a ratio as a line); otherwise draw separate charts. Never put more than two units in one chart.",
  "Write numbers as numbers (5184.3, not \"5,184.3\"), labels and years as strings (\"2020\"), and null for a missing value. The app adds thousands separators and aligns numbers.",
  "Use only numbers you actually retrieved or computed in this task. Do not round them into new claims, and do not invent values to fill a chart.",
  "FollowUpItem buttons send their text to you as the person's next message. Use them only for real next steps or a short choice.",
  "The block is a view inside the chat, not a saved result. Results the person keeps (documents, slides, spreadsheets, data) still go to files in the results folder.",
  "Write titles, labels, notes and buttons in the language of the conversation.",
];

export const EXAMPLE = "```openui-lang\n" + `root = Card([head, figs, combo, tbl, next])
head = CardHeader("Example: households and the benefit rate", "Values are illustrative")
figs = KeyFigures([k1, k2])
k1 = KeyFigure("Households, 2024", 120.5, "10 thousand")
k2 = KeyFigure("Benefit rate, 2024", 8.4, "%", "+1.2%p from 2020")
combo = ComboChart("Households and the benefit rate", ["2020", "2022", "2024"], [hh], [rate], "10 thousand", "%", "Example survey", ["Rate = recipients / households."])
hh = Series("Households", [110.0, 115.2, 120.5])
rate = Series("Benefit rate", [7.2, 7.9, 8.4])
tbl = Table("Households by region", ["Region", "Households", "Rate (%)"], [["North", 60.1, 8.0], ["South", 60.4, 8.8]], "10 thousand, %", "Example survey")
next = FollowUpBlock([FollowUpItem("Break the rate down by age")])` + "\n```";
