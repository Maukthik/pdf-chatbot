const $ = (id) => document.getElementById(id);
const IDEAS = ["How many days of leave can I carry over?", "What's the hotel limit in Paris?", "Do I need a doctor's note?"];
let doc = null;      // {id, name, pages}
let history = [];    // [{question, answer}]
let shown = 1;       // page in the viewer
let busy = false;
let wanted = "";      // address of the page image being shown

// Text from the PDF or the model is only ever added with textContent, never as HTML.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function call(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("Couldn't reach the app. Check your connection and try again.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Try again.");
    error.status = response.status;
    throw error;
  }
  return body;
}

function status(text, isError) {
  $("start-status").textContent = text;
  $("start-status").classList.toggle("error", Boolean(isError));
}

async function open(url, options, message) {
  if (busy) return;
  busy = true;
  $("choose").disabled = $("sample").disabled = true;
  status(message);
  try {
    doc = await call(url, options);
    history = [];
    $("docname").textContent = doc.name;
    $("docbar").hidden = $("work").hidden = false;
    $("start").hidden = true;
    $("log").replaceChildren(welcome(url.endsWith("/sample")));
    showPage(1);
    status("");
    $("question").focus();
  } catch (error) {
    status(error.message, true);
  } finally {
    busy = false;
    $("choose").disabled = $("sample").disabled = false;
  }
}

function welcome(isSample) {
  const box = el("div");
  box.append(el("p", "", `Ready. This PDF has ${doc.pages} ${doc.pages === 1 ? "page" : "pages"}.`));
  const blank = doc.pages_without_text.length;
  if (blank) {
    const which = blank > 8 ? `${blank} pages have` : `Page ${doc.pages_without_text.join(", ")} ${blank === 1 ? "has" : "have"}`;
    box.append(el("p", "note", `${which} no readable text, so answers can't use ${blank === 1 ? "it" : "them"}.`));
  }
  if (isSample) {
    const ideas = el("div", "ideas");
    for (const idea of IDEAS) {
      const button = el("button", "quiet", idea);
      button.onclick = () => ask(idea);
      ideas.append(button);
    }
    box.append(ideas);
  }
  return box;
}

function upload(file) {
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) return status("That file is over the 10 MB limit.", true);
  const form = new FormData();
  form.append("file", file);
  open("/api/documents", { method: "POST", body: form }, `Reading ${file.name}…`);
}

async function showPage(number, quote = "") {
  shown = number;
  const image = $("page");
  const url = `/api/documents/${doc.id}/pages/${number}.png?quote=${encodeURIComponent(quote)}`;
  wanted = url;
  image.classList.add("loading");
  image.alt = quote ? `Page ${number}, with this text highlighted: ${quote}` : `Page ${number}`;
  $("pagenum").textContent = `Page ${number} of ${doc.pages}`;
  $("prev").disabled = number <= 1;
  $("next").disabled = number >= doc.pages;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error();
    const blob = await response.blob();
    if (wanted !== url) return; // another page was opened while this one loaded
    URL.revokeObjectURL(image.src);
    image.src = URL.createObjectURL(blob);
    await image.decode();
    const top = Number(response.headers.get("X-Highlight-Top") || 0);
    $("sheet").scrollTop = Math.max(0, top * image.clientHeight - $("sheet").clientHeight / 3);
  } catch {
    if (wanted === url) $("pagenum").textContent = "Page couldn't load";
  }
  if (wanted === url) image.classList.remove("loading");
}

function select(button, citation) {
  document.querySelectorAll(".cite[aria-current]").forEach((b) => b.removeAttribute("aria-current"));
  button.setAttribute("aria-current", "true");
  showPage(citation.page, citation.quote);
}

function renderAnswer(box, result) {
  box.replaceChildren();
  if (!result.found) {
    box.append(el("p", "", "I couldn't find an answer to that in this PDF."));
  }
  let first = null;
  for (const part of result.parts) {
    const p = el("p", "", part.text);
    for (const citation of part.citations) {
      const button = el("button", "cite", `Page ${citation.page}`);
      button.title = citation.quote;
      button.onclick = () => { $("work").classList.add("reading"); select(button, citation); };
      p.append(button);
      first ??= [button, citation];
    }
    if (!part.citations.length) p.append(el("span", "unsourced", "No matching text found in the PDF. Check this yourself."));
    box.append(p);
  }
  if (result.pages_read < result.pages_total) {
    box.append(el("p", "note", `Searched ${result.pages_total} pages and read the ${result.pages_read} closest matches.`));
  }
  if (first) select(...first);
}

async function ask(question) {
  question = question.trim();
  if (!question || busy) return;
  busy = true;
  $("send").disabled = true;
  $("question").value = "";
  resize();
  const box = el("div", "a");
  box.append(el("p", "note", "Reading the pages…"));
  $("log").append(el("div", "q", question), box);
  $("log").scrollTop = $("log").scrollHeight;
  try {
    const result = await call(`/api/documents/${doc.id}/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: history.slice(-3) }),
    });
    renderAnswer(box, result);
    const answer = result.parts.map((p) => p.text).join(" ") || "Not found in the PDF.";
    history.push({ question, answer: answer.slice(0, 8000) });
  } catch (error) {
    box.replaceChildren(el("p", "error", error.message));
    if (error.status !== 404) $("question").value = question;
  } finally {
    busy = false;
    $("send").disabled = false;
    $("log").scrollTop = $("log").scrollHeight;
  }
}

function resize() {
  const box = $("question");
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight + 2}px`;
}

$("choose").onclick = () => $("file").click();
$("file").onchange = (e) => { upload(e.target.files[0]); e.target.value = ""; };
$("sample").onclick = () => open("/api/sample", { method: "POST" }, "Opening the sample…");
$("another").onclick = () => {
  if (busy) return;
  fetch(`/api/documents/${doc.id}`, { method: "DELETE" }).catch(() => {});
  doc = null;
  $("docbar").hidden = $("work").hidden = true;
  $("work").classList.remove("reading");
  $("start").hidden = false;
};
$("prev").onclick = () => showPage(shown - 1);
$("next").onclick = () => showPage(shown + 1);
$("back").onclick = () => $("work").classList.remove("reading");
$("ask").onsubmit = (e) => { e.preventDefault(); ask($("question").value); };
$("question").oninput = resize;
$("question").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask($("question").value); }
};
for (const name of ["dragover", "drop"]) document.addEventListener(name, (e) => e.preventDefault());
$("drop").addEventListener("dragover", () => $("drop").classList.add("over"));
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => { $("drop").classList.remove("over"); upload(e.dataTransfer.files[0]); });
