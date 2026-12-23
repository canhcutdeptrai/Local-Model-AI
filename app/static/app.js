import React, { useCallback, useEffect, useRef, useState } from "./vendor/react.js";
import { createRoot } from "./vendor/react-dom-client.js";
import htm from "./vendor/htm.js";
import markdownit from "./vendor/markdown-it.js";
import {
  Badge, Box, Button, Callout, Card, Code, DataList, Flex, Grid, Heading, IconButton, Link, SegmentedControl, Select,
  Spinner, Switch, Table, Text, TextArea, TextField, Theme, Tooltip, VisuallyHidden,
} from "./vendor/radix-themes.js";
import {
  ActivityLogIcon, ArchiveIcon, ChatBubbleIcon, CodeIcon, FileTextIcon, PlayIcon, StopIcon, CopyIcon, DashboardIcon, ExclamationTriangleIcon, GearIcon, InfoCircledIcon,
  MagnifyingGlassIcon, StackIcon, TrashIcon, UpdateIcon, UploadIcon,
} from "./vendor/radix-icons.js";

const html = htm.bind(React.createElement);
// Raw HTML in a file is shown as text, so a backed-up chat cannot run script in this page.
const markdown = markdownit({ html: false, linkify: false });
markdown.renderer.rules.link_open = (tokens, index, options, env, self) => {
  tokens[index].attrSet("target", "_blank");
  tokens[index].attrSet("rel", "noopener noreferrer");
  return self.renderToken(tokens, index, options);
};
const maxRefs = 30;
const titles = { home: "Tổng quan", projects: "Dự án", backup: "Sao lưu", activity: "Hoạt động", system: "Hệ thống" };
const toneColors = { success: "green", danger: "red", attention: "amber", accent: "blue", secondary: "gray" };
const syncTones = { updated: "success", error: "danger", diverged: "attention", skipped: "attention", behind: "attention" };
const syncNames = { updated: "Đã cập nhật", error: "Lỗi", diverged: "Lệch nhánh", skipped: "Giữ nguyên", behind: "Có bản mới" };
const triggers = { schedule: "Theo lịch", manual: "Bấm tay", cli: "Dòng lệnh", mcp: "MCP", watch: "Khi có thay đổi" };
const kinds = { context: "Ngữ cảnh", chat: "Lịch sử chat", shared: "Dùng chung", global: "Toàn máy" };
const emptyBackup = { enabled: true, hours: 3, remote: "", repo: "", machine: "", running: false, lastBackup: 0, runs: [], projects: {} };
const emptyData = { root: "", projects: [], sync: { enabled: true, minutes: 15, lastRound: 0 }, log: [], runs: [], backup: emptyBackup,
  agent: { model: "qwen2.5:7b", installed: true, serving: false, hasModel: true, loaded: false, on: false, starting: false, error: "", gapMinutes: 5 } };

async function api(method, url, body) {
  const response = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data || data.ok === false) {
    throw new Error(data?.error || "Hub không xử lý được yêu cầu.");
  }
  return data;
}

function timeAgo(time) {
  const seconds = (Date.now() - time) / 1000;
  if (seconds < 60) return "vừa xong";
  if (seconds < 3600) return Math.floor(seconds / 60) + " phút trước";
  if (seconds < 86400) return Math.floor(seconds / 3600) + " giờ trước";
  if (seconds < 86400 * 30) return Math.floor(seconds / 86400) + " ngày trước";
  return new Date(time).toLocaleDateString("vi-VN");
}

function searchKey(text) {
  return text.toLocaleLowerCase("vi").normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d");
}

function changeCount(project) {
  return (project.dirty || 0) + (project.untracked || 0);
}

function projectState(project) {
  const changes = changeCount(project);
  if (!project.git) return { tone: "secondary", label: "Không dùng Git" };
  if (project.syncing) return { tone: "accent", label: "Đang đồng bộ" };
  if (project.sync === false) return { tone: "secondary", label: "Đã tắt đồng bộ" };
  if (project.gitError) return { tone: "danger", label: "Git báo lỗi", action: true };
  if (project.lastSync?.state === "error") return { tone: "danger", label: "Lỗi đồng bộ", action: true };
  if (!project.upstream) return { tone: "secondary", label: "Chưa theo dõi remote" };
  if (project.ahead && project.behind) return { tone: "attention", label: "Lệch nhánh", action: true };
  if (project.behind) return { tone: "attention", label: "Chậm " + project.behind + " commit", action: true };
  if (changes) return { tone: "attention", label: changes + " thay đổi chưa commit" };
  if (project.ahead) return { tone: "accent", label: "Chưa đẩy " + project.ahead + " commit" };
  return { tone: "success", label: "Mới nhất" };
}

// What the user should know about a project that needs attention.
function attentionMessage(project) {
  if (project.gitError) return "Git không đọc được trạng thái dự án: " + project.gitError;
  return project.lastSync?.message || "Chưa đồng bộ lần nào.";
}

function parseRoute() {
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  if (parts[0] === "hoat-dong") return { view: "activity", project: null };
  if (parts[0] === "he-thong") return { view: "system", project: null };
  if (parts[0] === "sao-luu") return { view: "backup", project: null };
  if (parts[0] === "tep" && parts[1]) {
    try {
      return { view: "file", project: null, file: parts.slice(1).map(decodeURIComponent).join("/") };
    } catch {
      return { view: "backup", project: null };
    }
  }
  if (parts[0] !== "du-an") return { view: "home", project: null };
  if (!parts[1]) return { view: "projects", project: null };
  try {
    return { view: "project", project: decodeURIComponent(parts.slice(1).join("/")) };
  } catch {
    return { view: "projects", project: null };
  }
}

function projectHref(name) {
  return "#/du-an/" + encodeURIComponent(name);
}

function fileHref(path) {
  return "#/tep/" + path.split("/").map(encodeURIComponent).join("/");
}

async function copyText(text, announce, done) {
  try {
    await navigator.clipboard.writeText(text);
    announce(done);
  } catch {
    announce("Không sao chép được. Hãy chọn và sao chép bằng tay.");
  }
}

function Tone({ tone, children }) {
  return html`<${Badge} color=${toneColors[tone] || "gray"}>${children}<//>`;
}

function Clock({ at }) {
  const date = new Date(at);
  return html`<time dateTime=${date.toISOString()}>${date.toLocaleString("vi-VN", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
  })}</time>`;
}

function PageHead({ title, lead }) {
  return html`
    <header>
      <${Heading} as="h1" size="7" tabIndex="-1">${title}<//>
      ${lead && html`<${Text} as="p" size="3" color="gray" mt="1">${lead}<//>`}
    </header>`;
}

function Panel({ title, count, action, children }) {
  return html`
    <${Card} size="3" asChild>
      <section>
        <${Flex} align="center" gap="2" mb="4">
          <${Heading} as="h2" size="4">${title}<//>
          ${count ? html`<${Badge} color="gray" radius="full">${count}<//>` : null}
          ${action && html`<${Box} ml="auto">${action}<//>`}
        <//>
        ${children}
      </section>
    <//>`;
}

function Empty({ children }) {
  return html`<${Text} as="p" size="2" color="gray">${children}<//>`;
}

// A running sync button stays focusable (aria-disabled, not disabled), so keyboard focus is not lost while it is busy.
function SyncButton({ project, compact, onSync }) {
  const busy = project.syncing;
  const name = (busy ? "Đang đồng bộ " : "Đồng bộ ") + project.name;
  const click = () => { if (!busy) onSync(project.name); };
  const mark = busy ? html`<${Spinner} />` : html`<${UpdateIcon} />`;
  if (compact) {
    return html`
      <${Tooltip} content=${busy ? "Đang đồng bộ" : "Đồng bộ"}>
        <${IconButton} variant="soft" aria-label=${name} aria-disabled=${busy} onClick=${click}>${mark}<//>
      <//>`;
  }
  return html`<${Button} variant="soft" aria-label=${name} aria-disabled=${busy} onClick=${click}>${mark}<span class="btn-word">${busy ? "Đang đồng bộ" : "Đồng bộ"}</span><//>`;
}

function EventRow({ entry }) {
  return html`
    <li>
      <${Clock} at=${entry.at} />
      <span class="name"><${Link} href=${projectHref(entry.project)}>${entry.project}<//></span>
      <${Tone} tone=${syncTones[entry.state] || "secondary"}>${syncNames[entry.state] || entry.state}<//>
      <span class="wide">${entry.message}</span>
    </li>`;
}

function Stat({ term, value, note, tone }) {
  return html`
    <${Card} size="2">
      <${Text} as="p" size="2" color="gray">${term}<//>
      <${Text} as="p" size="7" weight="bold" color=${tone ? toneColors[tone] : undefined}>${value}<//>
      <${Text} as="p" size="1" color="gray">${note}<//>
    <//>`;
}

// Starts the local Qwen model. While it is on, the hub backs up soon after any project's context or chat changes.
function QwenCard({ agent, onToggle }) {
  const busy = agent.starting;
  const blocked = !agent.installed;
  const state = agent.on ? { tone: "success", label: "Đang chạy" }
    : busy ? { tone: "accent", label: "Đang khởi chạy" }
    : blocked ? { tone: "secondary", label: "Chưa cài Ollama" }
    : { tone: "secondary", label: "Đang tắt" };
  return html`
    <${Card} size="3" asChild>
      <section aria-labelledby="qwen-title">
        <${Flex} align="center" gap="3" wrap="wrap">
          <${Box} flexGrow="1" flexBasis="16rem" minWidth="0">
            <${Flex} align="center" gap="2" wrap="wrap">
              <${Heading} as="h2" size="4" id="qwen-title">Qwen<//>
              <${Code} variant="ghost" color="gray">${agent.model}<//>
              <${Tone} tone=${state.tone}>${state.label}<//>
            <//>
            <${Text} as="p" size="2" color="gray" mt="1">
              ${agent.on
                ? "Hub đang theo dõi các dự án: khi ngữ cảnh hoặc lịch sử chat thay đổi, hub tự sao lưu, cách nhau ít nhất " + agent.gapMinutes + " phút."
                : blocked ? "Cần cài Ollama (ollama.com) để chạy Qwen trên máy này."
                : "Bật model Qwen trên máy. Khi đang bật, hub tự sao lưu mỗi khi ngữ cảnh hoặc lịch sử chat của một dự án thay đổi."}
            <//>
          <//>
          <${Button} color=${agent.on ? "gray" : undefined} variant=${agent.on ? "soft" : "solid"} aria-disabled=${busy || blocked}
            onClick=${() => { if (!busy && !blocked) onToggle(!agent.on); }}>
            ${busy ? html`<${Spinner} />` : agent.on ? html`<${StopIcon} />` : html`<${PlayIcon} />`}
            ${busy ? "Đang khởi chạy" : agent.on ? "Dừng Qwen" : "Khởi chạy Qwen"}
          <//>
        <//>
        ${agent.error && html`
          <${Callout.Root} color="red" role="alert" mt="3" size="1">
            <${Callout.Icon}><${ExclamationTriangleIcon} /><//>
            <${Callout.Text}>${agent.error}<//>
          <//>`}
      </section>
    <//>`;
}

function FileRows({ files }) {
  return html`
    <ul class="rows">
      ${files.map((file) => html`
        <li key=${file.path}>
          ${file.kind === "chat" ? html`<${ChatBubbleIcon} aria-hidden="true" />` : html`<${FileTextIcon} aria-hidden="true" />`}
          <span class="grow"><${Link} href=${fileHref(file.path)}>${file.title || file.path.split("/").slice(file.project ? 2 : 0).join("/")}<//></span>
          <${Text} size="1" color="gray">${file.kind === "chat" ? file.path.split("/")[2] + " · " : ""}${timeAgo(file.modified)}<//>
        </li>`)}
    </ul>`;
}

function HomePage({ data, loaded, onSync, onAgent }) {
  const { projects, sync, runs, log } = data;
  const gitCount = projects.filter((project) => project.git).length;
  const need = projects.filter((project) => projectState(project).action);
  const changed = projects.filter(changeCount);
  const lastRun = runs[0];
  return html`
    <section class="page">
      <${PageHead} title="Tổng quan" lead=${loaded ? "Các dự án trong " + data.root : "Đang tải…"} />
      <${Grid} columns=${{ initial: "2", md: "4" }} gap="4">
        <${Stat} term="Dự án" value=${projects.length} note=${gitCount + " dự án dùng Git"} />
        <${Stat} term="Cần chú ý" value=${need.length} note="chậm, lệch nhánh hoặc lỗi" tone=${need.length ? "attention" : ""} />
        <${Stat} term="Đang sửa dở" value=${changed.length} note="có thay đổi chưa commit" />
        <${Stat} term="Lượt gần nhất" value=${sync.lastRound ? timeAgo(sync.lastRound) : "Chưa chạy"}
          tone=${lastRun && !lastRun.ok ? "danger" : ""}
          note=${lastRun ? (lastRun.ok ? "Thành công" : "Có lỗi") + " · " + lastRun.updated + " dự án được cập nhật"
            : sync.enabled ? "Tự chạy mỗi " + sync.minutes + " phút" : "Tự động đồng bộ đang tắt"} />
      <//>
      <${QwenCard} agent=${data.agent} onToggle=${onAgent} />
      <${Grid} columns=${{ initial: "1", md: "2" }} gap="4" align="start">
        <${Panel} title="Cần chú ý" count=${need.length}>
          ${need.length ? html`
            <ul class="rows">
              ${need.map((project) => {
                const state = projectState(project);
                return html`
                  <li key=${project.name}>
                    <span class="name grow"><${Link} href=${projectHref(project.name)}>${project.name}<//></span>
                    <${Tone} tone=${state.tone}>${state.label}<//>
                    <${SyncButton} project=${project} compact onSync=${onSync} />
                    <span class="wide">${attentionMessage(project)}</span>
                  </li>`;
              })}
            </ul>` : loaded && html`<${Empty}>Không có dự án nào chậm, lệch nhánh hoặc lỗi.<//>`}
        <//>
        <${Panel} title="Hoạt động gần đây" action=${html`<${Link} size="2" href="#/hoat-dong">Xem tất cả<//>`}>
          ${log.length ? html`<ol class="rows">${log.slice(0, 6).map((entry, index) => html`<${EventRow} key=${index} entry=${entry} />`)}</ol>`
            : loaded && html`<${Empty}>Chưa có sự kiện đồng bộ nào.<//>`}
        <//>
      <//>
    </section>`;
}

function ProjectsPage({ data, loaded, missing, onSync, onUpdate, announce }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("all");
  const { projects } = data;
  const need = projects.filter((project) => projectState(project).action);
  const changed = projects.filter(changeCount);
  const key = searchKey(query.trim());
  const pool = mode === "attention" ? need : mode === "changed" ? changed : projects;
  const visible = pool.filter((project) => !key || searchKey(project.name).includes(key));
  const emptyText = !projects.length ? "Chưa thấy dự án nào trong thư mục gốc."
    : key ? "Không có dự án nào khớp với từ khóa."
    : mode === "changed" ? "Không có dự án nào đang sửa dở."
    : "Không có dự án nào cần chú ý.";
  return html`
    <section class="page">
      <${PageHead} title="Dự án" lead=${loaded ? projects.length + " thư mục trong " + data.root : "Đang tải…"} />
      ${missing && html`
        <${Callout.Root} color="amber" role="alert">
          <${Callout.Icon}><${ExclamationTriangleIcon} /><//>
          <${Callout.Text}>Không tìm thấy dự án «${missing}».<//>
        <//>`}
      <${Flex} className="filter-bar" gap="3" wrap="wrap" align="center">
        <${TextField.Root} type="search" placeholder="Tìm dự án…" aria-label="Tìm dự án" value=${query}
          onChange=${(event) => setQuery(event.target.value)}>
          <${TextField.Slot}><${MagnifyingGlassIcon} /><//>
        <//>
        <${SegmentedControl.Root} value=${mode} onValueChange=${setMode} aria-label="Lọc theo trạng thái">
          <${SegmentedControl.Item} value="all">Tất cả<span class="seg-count"> (${projects.length})</span><//>
          <${SegmentedControl.Item} value="attention">Cần chú ý<span class="seg-count"> (${need.length})</span><//>
          <${SegmentedControl.Item} value="changed">Đang sửa dở<span class="seg-count"> (${changed.length})</span><//>
        <//>
      <//>
      ${visible.length ? html`
        <${Table.Root} variant="surface">
          <${Table.Header}>
            <${Table.Row}>
              <${Table.ColumnHeaderCell}>Dự án<//>
              <${Table.ColumnHeaderCell} className="col-status">Trạng thái<//>
              <${Table.ColumnHeaderCell} className="col-branch">Nhánh<//>
              <${Table.ColumnHeaderCell} className="col-commit">Commit gần nhất<//>
              <${Table.ColumnHeaderCell} className="col-auto">Đồng bộ<//>
              <${Table.ColumnHeaderCell} justify="end"><${VisuallyHidden}>Thao tác<//><//>
            <//>
          <//>
          <${Table.Body}>
            ${visible.map((project) => {
              const state = projectState(project);
              return html`
                <${Table.Row} key=${project.name} align="center">
                  <${Table.RowHeaderCell} className="col-name">
                    <${Link} weight="medium" href=${projectHref(project.name)}>${project.name}<//>
                    <span class="only-narrow"><${Tone} tone=${state.tone}>${state.label}<//></span>
                  <//>
                  <${Table.Cell} className="col-status"><${Tone} tone=${state.tone}>${state.label}<//><//>
                  <${Table.Cell} className="col-branch">
                    <${Text} as="div" color="gray" className="clip" title=${project.branch || ""}>${project.git ? project.branch || "Không rõ" : ""}<//>
                  <//>
                  <${Table.Cell} className="col-commit">
                    <${Text} as="div" color="gray" className="clip" title=${project.subject || ""}>
                      ${project.subject ? project.subject + (project.committedAt ? " · " + timeAgo(project.committedAt) : "") : ""}
                    <//>
                  <//>
                  <${Table.Cell} className="col-auto">
                    ${project.git && html`
                      <${Switch} checked=${project.sync !== false} aria-label=${"Đồng bộ Git cho " + project.name}
                        onCheckedChange=${async (checked) => {
                          await onUpdate(project.name, { sync: checked });
                          announce((checked ? "Đã bật" : "Đã tắt") + " đồng bộ Git cho " + project.name + ".");
                        }} />`}
                  <//>
                  <${Table.Cell} justify="end" className="col-action">
                    ${project.git && html`<${SyncButton} project=${project} onSync=${onSync} />`}
                  <//>
                <//>`;
            })}
          <//>
        <//>` : loaded && html`<${Card} size="3"><${Empty}>${emptyText}<//><//>`}
    </section>`;
}

function CommitRow({ commit }) {
  return html`
    <li>
      <${Code} variant="ghost" color="gray">${commit.hash}<//>
      <span class="grow">${commit.subject}</span>
      <${Text} size="1" color="gray">${commit.author + (commit.at ? " · " + timeAgo(commit.at) : "")}<//>
    </li>`;
}

function Fact({ term, children }) {
  return html`
    <${DataList.Item}>
      <${DataList.Label} minWidth="140px">${term}<//>
      <${DataList.Value}><span class="path">${children}</span><//>
    <//>`;
}

function Option({ id, label, note, checked, disabled, onChange }) {
  return html`
    <${Flex} gap="3" align="start">
      <${Switch} id=${id} checked=${checked} disabled=${disabled} aria-describedby=${id + "-note"} onCheckedChange=${onChange} mt="1" />
      <${Box}>
        <${Text} as="label" htmlFor=${id} size="2" weight="medium">${label}<//>
        <${Text} as="p" size="1" color="gray" id=${id + "-note"}>${note}<//>
      <//>
    <//>`;
}

// Notes are kept in the editor while typing, so a poll never replaces text that is not saved yet.
function NotesPanel({ project, onUpdate }) {
  const [value, setValue] = useState(project.notes);
  const [status, setStatus] = useState("Ghi chú được lưu tự động.");
  const pending = useRef(null);
  const timer = useRef(0);
  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    if (pending.current === null) return;
    const text = pending.current;
    pending.current = null;
    const saved = await onUpdate(project.name, { notes: text });
    if (pending.current === null) {
      setStatus(saved ? "Đã lưu ghi chú." : "Chưa lưu được ghi chú. Hub sẽ thử lại khi bạn sửa tiếp.");
    }
  }, [project.name, onUpdate]);
  useEffect(() => {
    const hidden = () => { if (document.hidden) flush(); };
    document.addEventListener("visibilitychange", hidden);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      flush();
    };
  }, [flush]);
  return html`
    <${Panel} title=${html`<label for="notes">Ghi chú dự án</label>`}>
      <${TextArea} id="notes" rows="7" maxLength="8000" resize="vertical" aria-describedby="notes-status"
        placeholder="Mục tiêu, quy ước, việc đang làm…" value=${value} onBlur=${flush}
        onChange=${(event) => {
          setValue(event.target.value);
          pending.current = event.target.value;
          setStatus("Đang lưu…");
          clearTimeout(timer.current);
          timer.current = setTimeout(flush, 500);
        }} />
      <${Text} as="p" size="1" color="gray" mt="2" id="notes-status" role="status">${status}<//>
    <//>`;
}

function RefsPanel({ project, onUpdate, announce, showError }) {
  const [text, setText] = useState("");
  const add = (event) => {
    event.preventDefault();
    const ref = text.replace(/\s+/g, " ").trim();
    if (!ref) return;
    if (project.refs.includes(ref)) {
      announce("Tài liệu này đã có trong danh sách.");
    } else if (project.refs.length >= maxRefs) {
      showError("Danh sách tài liệu tham khảo đã đầy. Hãy xóa bớt mục cũ.");
    } else {
      onUpdate(project.name, { refs: [...project.refs, ref] });
      announce("Đã thêm tài liệu tham khảo.");
    }
    setText("");
  };
  return html`
    <${Panel} title="Tài liệu tham khảo" count=${project.refs.length}>
      ${project.refs.length > 0 && html`
        <ul class="rows">
          ${project.refs.map((ref) => html`
            <li key=${ref}>
              <span class="grow">
                ${/^https?:\/\//i.test(ref) ? html`<${Link} href=${ref} target="_blank" rel="noopener noreferrer">${ref}<//>` : ref}
              </span>
              <${Tooltip} content="Xóa tài liệu tham khảo">
                <${IconButton} variant="ghost" color="gray" aria-label=${"Xóa tài liệu tham khảo: " + ref}
                  onClick=${() => {
                    onUpdate(project.name, { refs: project.refs.filter((entry) => entry !== ref) });
                    announce("Đã xóa tài liệu tham khảo.");
                    document.getElementById("ref-input")?.focus();
                  }}><${TrashIcon} /><//>
              <//>
            </li>`)}
        </ul>`}
      <form onSubmit=${add}>
        <${Flex} gap="2" mt=${project.refs.length ? "4" : "0"}>
          <${Box} flexGrow="1">
            <${TextField.Root} id="ref-input" maxLength="500" aria-label="Liên kết hoặc đường dẫn mới"
              placeholder="Dán liên kết hoặc đường dẫn…" value=${text} onChange=${(event) => setText(event.target.value)} />
          <//>
          <${Button} type="submit" variant="soft">Thêm<//>
        <//>
      </form>
    <//>`;
}

function ProjectPage({ project, files, onSync, onUpdate, announce, showError }) {
  const context = files.filter((file) => file.kind === "context");
  const chats = files.filter((file) => file.kind === "chat");
  const [detail, setDetail] = useState(null);
  const state = projectState(project);
  const sync = project.lastSync;
  // Commits and changed files are fetched again only when the project's Git state moved.
  const gitKey = [project.name, project.head, project.dirty, project.untracked, project.ahead, project.behind].join("|");
  useEffect(() => {
    if (!project.git || project.syncing) return undefined;
    let current = true;
    api("GET", "/api/project?name=" + encodeURIComponent(project.name))
      .then((data) => { if (current) setDetail(data.result); })
      .catch(() => {});
    return () => { current = false; };
  }, [gitKey, project.git, project.syncing]);

  const message = !project.git
    ? { tone: "accent", text: "Thư mục này không dùng Git nên hub chỉ lưu ghi chú và tài liệu tham khảo." }
    : project.gitError ? { tone: "danger", text: "Git không đọc được trạng thái dự án: " + project.gitError }
    : sync && sync.state !== "current" ? { tone: syncTones[sync.state] || "accent", text: sync.message }
    : null;
  const changes = [
    project.dirty ? project.dirty + " tệp đã sửa" : "",
    project.untracked ? project.untracked + " tệp chưa theo dõi" : "",
  ].filter(Boolean).join(" · ");
  const set = async (changes, what) => {
    await onUpdate(project.name, changes);
    announce((Object.values(changes)[0] ? "Đã bật " : "Đã tắt ") + what + " cho " + project.name + ".");
  };
  const copyPath = async () => {
    try {
      await navigator.clipboard.writeText(project.path);
      announce("Đã sao chép đường dẫn.");
    } catch {
      announce("Không sao chép được. Hãy chọn và sao chép đường dẫn.");
    }
  };

  return html`
    <article class="page">
      <nav aria-label="Đường dẫn">
        <${Flex} gap="2" align="center">
          <${Link} size="2" href="#/du-an">Dự án<//>
          <${Text} size="2" color="gray" aria-hidden="true">/<//>
          <${Text} size="2" color="gray">${project.name}<//>
        <//>
      </nav>
      <${Flex} justify="between" align="start" gap="4" wrap="wrap">
        <${Box} minWidth="0">
          <${Heading} as="h1" size="7" tabIndex="-1">${project.name}<//>
          <${Flex} align="center" gap="2" mt="1">
            <${Code} variant="ghost" color="gray" className="path">${project.path}<//>
            <${Tooltip} content="Sao chép đường dẫn">
              <${IconButton} variant="ghost" color="gray" size="1" aria-label="Sao chép đường dẫn" onClick=${copyPath}><${CopyIcon} /><//>
            <//>
          <//>
        <//>
        <${Badge} size="2" color=${toneColors[state.tone]}>${state.label}<//>
      <//>
      ${message && html`
        <${Callout.Root} color=${toneColors[message.tone]}>
          <${Callout.Icon}>${message.tone === "accent" ? html`<${InfoCircledIcon} />` : html`<${ExclamationTriangleIcon} />`}<//>
          <${Callout.Text}>${message.text}<//>
        <//>`}
      <${Flex} gap="4" align="center" wrap="wrap">
        ${project.git && html`<${SyncButton} project=${project} onSync=${onSync} />`}
        <${Button} variant="outline" asChild><a href=${"vscode://file" + encodeURI(project.path)}><${CodeIcon} />Mở trong VS Code</a><//>
      <//>
      <${Grid} columns=${{ initial: "1", md: "3fr 2fr" }} gap="4" align="start">
        <${Flex} direction="column" gap="4" minWidth="0">
          ${project.git && html`
            <${Panel} title="Git">
              <${DataList.Root} orientation=${{ initial: "vertical", sm: "horizontal" }}>
                <${Fact} term="Nhánh">${project.branch || "Không rõ"}<//>
                ${project.head && html`
                  <${Fact} term="Commit hiện tại">
                    <${Code} variant="ghost" color="gray">${project.head}<//>${" " + project.subject + (project.committedAt ? " · " + timeAgo(project.committedAt) : "")}
                  <//>`}
                ${project.remote && html`
                  <${Fact} term="Remote">
                    ${/^https?:\/\//.test(project.remote)
                      ? html`<${Link} href=${project.remote.replace(/\.git$/, "")} target="_blank" rel="noopener noreferrer">${project.remote}<//>`
                      : project.remote}
                  <//>`}
                ${!project.gitError && html`
                  <${Fact} term="So với remote">
                    ${!project.upstream ? "Nhánh chưa theo dõi nhánh nào trên remote"
                      : !project.ahead && !project.behind ? "Khớp với remote theo lần tải gần nhất"
                      : "Đi trước " + project.ahead + " commit · chậm " + project.behind + " commit"}
                  <//>`}
                ${!project.gitError && html`<${Fact} term="Thay đổi trên máy">${changes || "Không có"}<//>`}
                <${Fact} term="Đồng bộ gần nhất">${sync ? timeAgo(sync.at) + " · " + sync.message : "Chưa đồng bộ lần nào"}<//>
              <//>
            <//>`}
          ${project.git && detail?.incoming.length > 0 && html`
            <${Panel} title="Commit mới trên remote" count=${project.behind || detail.incoming.length}>
              <ol class="rows">${detail.incoming.map((commit) => html`<${CommitRow} key=${commit.hash} commit=${commit} />`)}</ol>
            <//>`}
          ${project.git && detail?.changes.length > 0 && html`
            <${Panel} title="Thay đổi chưa commit" count=${detail.changesTotal}>
              <ul class="rows">
                ${detail.changes.map((change) => html`
                  <li key=${change.path}><${Code} variant="ghost" color="gray">${change.code}<//><span class="grow">${change.path}</span></li>`)}
                ${detail.changesTotal > detail.changes.length && html`
                  <li><${Text} color="gray">… và ${detail.changesTotal - detail.changes.length} tệp khác.<//></li>`}
              </ul>
            <//>`}
          ${project.git && html`
            <${Panel} title="Commit gần đây">
              ${!detail ? html`<${Empty}>Đang tải…<//>`
                : !detail.commits.length ? html`<${Empty}>Chưa có commit nào.<//>`
                : html`<ol class="rows">${detail.commits.map((commit) => html`<${CommitRow} key=${commit.hash} commit=${commit} />`)}</ol>`}
            <//>`}
        <//>
        <${Flex} direction="column" gap="4" minWidth="0">
          <${Panel} title="Cài đặt dự án">
            <${Flex} direction="column" gap="4">
              ${project.git && html`
                <${Option} id="opt-sync" label="Đồng bộ Git" checked=${project.sync !== false}
                  note="Khi tắt, hub bỏ qua dự án này trong các lượt đồng bộ theo lịch và Đồng bộ tất cả. Nút Đồng bộ của riêng dự án vẫn dùng được."
                  onChange=${(checked) => set({ sync: checked }, "đồng bộ Git")} />
                <${Option} id="opt-auto" label="Tự cập nhật từ Git" checked=${project.autoUpdate} disabled=${project.sync === false}
                  note="Khi tắt, hub chỉ tải thông tin từ remote và báo có bản mới, không đổi tệp của dự án."
                  onChange=${(checked) => set({ autoUpdate: checked }, "tự cập nhật")} />`}
              <${Option} id="opt-backup" label="Sao lưu ngữ cảnh và lịch sử chat" checked=${project.backup !== false}
                note="Khi tắt, dự án này bị gỡ khỏi bản sao lưu và tệp dùng chung ở lượt sao lưu kế tiếp. Lịch sử Git của repo sao lưu vẫn giữ các bản cũ."
                onChange=${(checked) => set({ backup: checked }, "sao lưu")} />
            <//>
          <//>
          <${NotesPanel} project=${project} onUpdate=${onUpdate} />
          <${RefsPanel} project=${project} onUpdate=${onUpdate} announce=${announce} showError=${showError} />
          <${Panel} title="Ngữ cảnh" count=${context.length}>
            ${context.length ? html`<${FileRows} files=${context} />`
              : html`<${Empty}>Chưa có tệp ngữ cảnh nào của dự án này trong bản sao lưu.<//>`}
          <//>
          <${Panel} title="Lịch sử chat" count=${chats.length}>
            ${chats.length ? html`<${FileRows} files=${chats} />`
              : html`<${Empty}>Chưa có phiên chat Claude Code hay Codex nào của dự án này trong bản sao lưu.<//>`}
          <//>
        <//>
      <//>
    </article>`;
}

function ActivityPage({ data, loaded }) {
  return html`
    <section class="page">
      <${PageHead} title="Hoạt động" lead="Mỗi lượt đồng bộ và mỗi lần một dự án được cập nhật, giữ nguyên hoặc gặp lỗi." />
      <${Panel} title="Lượt đồng bộ">
        ${data.runs.length ? html`
          <ol class="rows">
            ${data.runs.map((run) => html`
              <li key=${run.at}>
                <${Clock} at=${run.at} />
                <${Tone} tone=${run.ok ? "success" : "danger"}>${run.ok ? "Thành công" : "Có lỗi"}<//>
                <span class="grow">${run.projects} dự án: ${run.updated} cập nhật, ${run.current} đã mới nhất, ${run.held} giữ nguyên, ${run.error} lỗi</span>
                <${Text} size="1" color="gray">${(triggers[run.trigger] || run.trigger) + " · " + run.seconds.toLocaleString("vi-VN") + " giây"}<//>
              </li>`)}
          </ol>` : loaded && html`<${Empty}>Chưa chạy lượt đồng bộ nào.<//>`}
      <//>
      <${Panel} title="Sự kiện theo dự án">
        ${data.log.length ? html`<ol class="rows">${data.log.map((entry, index) => html`<${EventRow} key=${index} entry=${entry} />`)}</ol>`
          : loaded && html`<${Empty}>Chưa có sự kiện nào.<//>`}
      <//>
    </section>`;
}

function BackupPage({ backup, agent, catalog, loaded, onRun, onSave, onAgent, announce }) {
  const common = catalog.files.filter((file) => !file.project);
  const hint = "Khi cần dữ liệu hoặc ngữ cảnh của dự án khác trên máy này, hãy đọc tệp " + catalog.shared;
  const [remote, setRemote] = useState(null);
  const last = backup.runs[0];
  const typed = remote ?? backup.remote;
  const names = Object.keys(backup.projects).sort((a, b) => a.localeCompare(b, "vi"));
  const save = (changes) => onSave({ enabled: backup.enabled, hours: backup.hours, remote: backup.remote, ...changes });
  return html`
    <section class="page">
      <${PageHead} title="Sao lưu" lead="Ngữ cảnh và lịch sử chat của từng dự án được chép vào một repo Git riêng, rồi đẩy lên GitHub." />
      ${loaded && !backup.remote && html`
        <${Callout.Root} color="amber">
          <${Callout.Icon}><${InfoCircledIcon} /><//>
          <${Callout.Text}>Chưa đặt repo GitHub, nên bản sao lưu chỉ nằm trên máy này. Hãy tạo một repo riêng tư trên GitHub rồi dán địa chỉ vào mục Cài đặt bên dưới.<//>
        <//>`}
      ${last && !last.ok && html`
        <${Callout.Root} color="red" role="alert">
          <${Callout.Icon}><${ExclamationTriangleIcon} /><//>
          <${Callout.Text}>
            Lượt sao lưu gần nhất có lỗi: ${last.error}
            ${last.skipped.length > 0 && html`<br />Tệp không được chép: ${last.skipped.join(", ")}`}
          <//>
        <//>`}
      <${QwenCard} agent=${agent} onToggle=${onAgent} />
      <${Grid} columns=${{ initial: "1", md: "3fr 2fr" }} gap="4" align="start">
        <${Flex} direction="column" gap="4" minWidth="0">
          <${Panel} title="Trạng thái" action=${html`
            <${Button} aria-disabled=${backup.running} onClick=${() => { if (!backup.running) onRun(); }}>
              ${backup.running ? html`<${Spinner} />` : html`<${UploadIcon} />`}${backup.running ? "Đang sao lưu" : "Sao lưu ngay"}
            <//>`}>
            <${DataList.Root} orientation=${{ initial: "vertical", sm: "horizontal" }}>
              <${Fact} term="Lượt gần nhất">${backup.lastBackup ? timeAgo(backup.lastBackup) : "Chưa sao lưu lần nào"}<//>
              ${last && html`
                <${Fact} term="Kết quả">
                  <${Tone} tone=${last.ok ? "success" : "danger"}>${last.ok ? "Thành công" : "Có lỗi"}<//>
                  ${" " + last.files + " tệp · " + last.copied + " chép mới · " + last.deleted + " xóa · Git: " + last.git}
                <//>`}
              ${last && last.masked > 0 && html`<${Fact} term="Đã che">${last.masked} chuỗi giống bí mật trong lịch sử chat<//>`}
              <${Fact} term="Đẩy lên">${backup.remote ? html`<${Code} variant="ghost" color="gray">${backup.remote}<//>` : "Chưa đặt repo"}<//>
              <${Fact} term="Repo trên máy"><${Code} variant="ghost" color="gray">${backup.repo}<//><//>
              <${Fact} term="Thư mục của máy này"><${Code} variant="ghost" color="gray">${backup.machine}<//><//>
            <//>
          <//>
          <${Panel} title="Theo dự án" count=${names.length}>
            ${names.length ? html`
              <${Table.Root} variant="ghost">
                <${Table.Header}>
                  <${Table.Row}>
                    <${Table.ColumnHeaderCell}>Dự án<//>
                    <${Table.ColumnHeaderCell} justify="end">Tệp ngữ cảnh<//>
                    <${Table.ColumnHeaderCell} justify="end">Phiên chat<//>
                  <//>
                <//>
                <${Table.Body}>
                  ${names.map((name) => html`
                    <${Table.Row} key=${name}>
                      <${Table.RowHeaderCell}><${Link} href=${projectHref(name)}>${name}<//><//>
                      <${Table.Cell} justify="end">${backup.projects[name].context}<//>
                      <${Table.Cell} justify="end">${backup.projects[name].chats}<//>
                    <//>`)}
                <//>
              <//>` : loaded && html`<${Empty}>Chưa có lượt sao lưu nào. Bấm Sao lưu ngay để chạy lượt đầu.<//>`}
          <//>
          <${Panel} title="Tệp dùng chung cho các dự án" count=${common.length}>
            ${catalog.shared ? html`
              <${Text} as="p" size="2" color="gray" mb="3">
                <${Code} variant="ghost" color="gray">shared-context.md<//> liệt kê thư mục, tệp ngữ cảnh, memory và lịch sử chat của mọi dự án.
                Đưa tệp này cho một dự án để AI trong dự án đó lấy được dữ liệu của các dự án khác: dán dòng hướng dẫn vào
                <${Code} variant="ghost" color="gray">CLAUDE.md<//> hoặc <${Code} variant="ghost" color="gray">AGENTS.md<//> của dự án.
              <//>
              <${Flex} gap="2" wrap="wrap" mb="4">
                <${Button} variant="soft" onClick=${() => copyText(hint, announce, "Đã sao chép dòng hướng dẫn.")}><${CopyIcon} />Sao chép dòng hướng dẫn<//>
                <${Button} variant="outline" onClick=${() => copyText(catalog.shared, announce, "Đã sao chép đường dẫn.")}><${CopyIcon} />Sao chép đường dẫn tệp<//>
              <//>
              ${common.length > 0 && html`<${FileRows} files=${common} />`}`
              : html`<${Empty}>Tệp này được tạo ở lượt sao lưu đầu tiên.<//>`}
          <//>
        <//>
        <${Flex} direction="column" gap="4" minWidth="0">
          <${Panel} title="Cài đặt">
            <${Flex} direction="column" gap="4">
              <${Text} as="label" size="2" weight="medium">
                <${Flex} gap="2" align="center">
                  <${Switch} checked=${backup.enabled} onCheckedChange=${(enabled) => save({ enabled })} />
                  Tự động sao lưu theo chu kỳ
                <//>
              <//>
              <${Flex} gap="3" align="center">
                <${Text} size="2" weight="medium" id="backup-hours-label">Chu kỳ<//>
                <${Select.Root} value=${String(backup.hours)} disabled=${!backup.enabled}
                  onValueChange=${(hours) => save({ hours: Number(hours) })}>
                  <${Select.Trigger} aria-labelledby="backup-hours-label" />
                  <${Select.Content}>
                    ${[1, 3, 6, 12, 24].map((hours) => html`<${Select.Item} key=${hours} value=${String(hours)}>${hours} giờ<//>`)}
                  <//>
                <//>
              <//>
              <form onSubmit=${async (event) => {
                event.preventDefault();
                if (await save({ remote: typed.trim() })) setRemote(null);
              }}>
                <${Text} as="label" size="2" weight="medium" htmlFor="backup-remote">Repo GitHub riêng tư<//>
                <${Flex} gap="2" mt="1">
                  <${Box} flexGrow="1">
                    <${TextField.Root} id="backup-remote" value=${typed} aria-describedby="backup-remote-note"
                      placeholder="https://github.com/tai-khoan/repo.git" onChange=${(event) => setRemote(event.target.value)} />
                  <//>
                  <${Button} type="submit" variant="soft">Lưu<//>
                <//>
                <${Text} as="p" size="1" color="gray" mt="2" id="backup-remote-note">
                  Hub dùng đăng nhập Git sẵn có của máy để đẩy, và từ chối đẩy lên repo công khai. Để trống nếu chỉ muốn giữ bản sao lưu trên máy.
                <//>
              </form>
            <//>
          <//>
          <${Panel} title="Lượt sao lưu">
            ${backup.runs.length ? html`
              <ol class="rows">
                ${backup.runs.slice(0, 8).map((run) => html`
                  <li key=${run.at}>
                    <${Clock} at=${run.at} />
                    <${Tone} tone=${run.ok ? "success" : "danger"}>${run.ok ? "Thành công" : "Có lỗi"}<//>
                    <${Text} size="1" color="gray">${triggers[run.trigger] || run.trigger}<//>
                    <span class="wide">${run.files} tệp, ${run.copied} chép mới · Git: ${run.git}</span>
                  </li>`)}
              </ol>` : loaded && html`<${Empty}>Chưa có lượt sao lưu nào.<//>`}
          <//>
        <//>
      <//>
    </section>`;
}

function FilePage({ path, files, announce }) {
  const [state, setState] = useState({ path: "", text: null, file: "", error: "" });
  const entry = files.find((file) => file.path === path);
  const stamp = entry?.modified || 0;
  useEffect(() => {
    let current = true;
    api("GET", "/api/backup/file?path=" + encodeURIComponent(path))
      .then((answer) => { if (current) setState({ ...answer.result, error: "" }); })
      .catch((failure) => { if (current) setState({ path, text: null, file: "", error: failure.message }); });
    return () => { current = false; };
  }, [path, stamp]);
  const parts = path.split("/");
  const project = parts.length > 2 && parts[0] !== "_global" ? parts[0] : "";
  const name = parts[parts.length - 1];
  const ready = state.path === path && state.text !== null;
  return html`
    <article class="page">
      <nav aria-label="Đường dẫn">
        <${Flex} gap="2" align="center" wrap="wrap">
          ${project ? html`
            <${Link} size="2" href="#/du-an">Dự án<//>
            <${Text} size="2" color="gray" aria-hidden="true">/<//>
            <${Link} size="2" href=${projectHref(project)}>${project}<//>`
            : html`<${Link} size="2" href="#/sao-luu">Sao lưu<//>`}
          <${Text} size="2" color="gray" aria-hidden="true">/<//>
          <${Text} size="2" color="gray">${name}<//>
        <//>
      </nav>
      <${Flex} justify="between" align="start" gap="4" wrap="wrap">
        <${Box} minWidth="0">
          <${Heading} as="h1" size="6" tabIndex="-1">${entry?.title || name}<//>
          <${Flex} align="center" gap="2" mt="1" wrap="wrap">
            <${Tone} tone="secondary">${kinds[entry?.kind] || "Tệp sao lưu"}<//>
            <${Code} variant="ghost" color="gray" className="path">${path}<//>
            ${entry && html`<${Text} size="1" color="gray">Sao lưu ${timeAgo(entry.modified)}<//>`}
          <//>
        <//>
        ${ready && html`
          <${Button} variant="soft" onClick=${() => copyText(state.file, announce, "Đã sao chép đường dẫn.")}><${CopyIcon} />Sao chép đường dẫn<//>`}
      <//>
      ${state.error && state.path === path && html`
        <${Callout.Root} color="red" role="alert">
          <${Callout.Icon}><${ExclamationTriangleIcon} /><//>
          <${Callout.Text}>${state.error}<//>
        <//>`}
      ${ready ? html`<${Card} size="3"><div class="markdown" dangerouslySetInnerHTML=${{ __html: markdown.render(state.text) }}></div><//>`
        : !state.error && html`<${Empty}>Đang tải…<//>`}
    </article>`;
}

function Part({ name, description, status, tone }) {
  return html`
    <li>
      <span class="grow"><${Text} as="div" weight="medium">${name}<//><${Text} as="div" color="gray">${description}<//></span>
      <${Tone} tone=${tone}>${status}<//>
    </li>`;
}

function SystemPage({ sync, system, onSave }) {
  return html`
    <section class="page">
      <${PageHead} title="Hệ thống" lead="Lịch đồng bộ, các cách gọi hub và nơi lưu cấu hình, dữ liệu." />
      <${Panel} title="Đồng bộ tự động">
        <${Flex} direction="column" gap="4">
          <${Box}>
            <${Text} as="label" size="2" weight="medium">
              <${Flex} gap="2" align="center">
                <${Switch} checked=${sync.enabled} aria-describedby="auto-sync-note"
                  onCheckedChange=${(enabled) => onSave({ enabled, minutes: sync.minutes })} />
                Tự động đồng bộ theo chu kỳ
              <//>
            <//>
            <${Text} as="p" size="2" color="gray" mt="1" id="auto-sync-note">
              Mỗi chu kỳ, hub tải thay đổi từ Git cho mọi dự án và cập nhật những dự án đang bật tự cập nhật.
            <//>
          <//>
          <${Flex} gap="3" align="center">
            <${Text} size="2" weight="medium" id="sync-minutes-label">Chu kỳ đồng bộ<//>
            <${Select.Root} value=${String(sync.minutes)} disabled=${!sync.enabled}
              onValueChange=${(minutes) => onSave({ enabled: sync.enabled, minutes: Number(minutes) })}>
              <${Select.Trigger} aria-labelledby="sync-minutes-label" />
              <${Select.Content}>
                ${[5, 15, 30, 60].map((minutes) => html`<${Select.Item} key=${minutes} value=${String(minutes)}>${minutes} phút<//>`)}
              <//>
            <//>
          <//>
        <//>
      <//>
      ${system && html`
        <${Panel} title="Thành phần">
          <ul class="rows">
            <${Part} name="Giao diện web" description="Trang này. Chạy bằng python3 run.py, tự đồng bộ theo chu kỳ khi đang mở."
              status="Đang chạy" tone="success" />
            <${Part} name="Máy chủ MCP projects" description="Để Claude Code gọi hub bằng công cụ. Khai báo trong .mcp.json."
              status=${system.tools.length + " công cụ"} tone="accent" />
            <${Part} name="Dòng lệnh" description="python3 run.py sync chạy một lượt đồng bộ, python3 run.py backup chạy một lượt sao lưu, python3 run.py status in trạng thái."
              status="Sẵn sàng" tone="secondary" />
            <${Part} name="Tác vụ nền của macOS"
              description=${system.launchAgent ? "Đồng bộ và sao lưu theo chu kỳ kể cả khi không mở giao diện."
                : "Chạy scripts/register-sync-task.sh --register để đồng bộ và sao lưu kể cả khi không mở giao diện."}
              status=${system.launchAgent ? "Đã cài" : "Chưa cài"} tone=${system.launchAgent ? "success" : "secondary"} />
          </ul>
        <//>
        <${Panel} title="Công cụ MCP" count=${system.tools.length}>
          <ul class="rows">
            ${system.tools.map((tool) => html`<li key=${tool.name}><${Code} variant="soft">${tool.name}<//><span class="grow">${tool.description}</span></li>`)}
          </ul>
        <//>
        <${Panel} title="Cấu hình và dữ liệu">
          <${DataList.Root} orientation=${{ initial: "vertical", sm: "horizontal" }}>
            <${Fact} term="Thư mục gốc"><${Code} variant="ghost" color="gray">${system.root}<//><//>
            <${Fact} term="Bỏ qua">${system.exclude.length ? system.exclude.join(", ") : "Không bỏ qua thư mục nào"}<//>
            <${Fact} term="Tệp cấu hình"><${Code} variant="ghost" color="gray">${system.configFile}<//><//>
            <${Fact} term="Thư mục dữ liệu">
              <${Code} variant="ghost" color="gray">${system.dataDir}<//> · state.json giữ ghi chú, tài liệu tham khảo và nhật ký; sync-run.log ghi một dòng cho mỗi lượt.
            <//>
            <${Fact} term="Cổng">${system.port}<//>
          <//>
        <//>`}
    </section>`;
}

function usePrefersDark() {
  const query = matchMedia("(prefers-color-scheme: dark)");
  const [dark, setDark] = useState(query.matches);
  useEffect(() => {
    const change = () => setDark(query.matches);
    query.addEventListener("change", change);
    return () => query.removeEventListener("change", change);
  }, []);
  return dark;
}

function App() {
  const dark = usePrefersDark();
  const [data, setData] = useState(emptyData);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(null);
  const [live, setLive] = useState("");
  const [route, setRoute] = useState(parseRoute);
  const [system, setSystem] = useState(null);
  const [catalog, setCatalog] = useState({ folder: "", shared: "", files: [] });
  const latest = useRef(emptyData);
  const timer = useRef(0);
  const refreshing = useRef(false);
  const moved = useRef(false);

  const change = useCallback((update) => {
    latest.current = update(latest.current);
    setData(latest.current);
  }, []);
  const patchProject = useCallback((name, changes) => {
    change((now) => ({ ...now, projects: now.projects.map((project) => project.name === name ? { ...project, ...changes } : project) }));
  }, [change]);
  const showError = useCallback((text) => setError(text ? { text } : null), []);

  const refresh = useCallback(async () => {
    if (refreshing.current) return;
    refreshing.current = true;
    clearTimeout(timer.current);
    try {
      const next = await api("GET", "/api/overview");
      const wasSyncing = new Set(latest.current.projects.filter((project) => project.syncing).map((project) => project.name));
      const finished = next.projects.filter((project) => wasSyncing.has(project.name) && !project.syncing && project.lastSync);
      if (finished.length) setLive(finished.map((project) => project.name + ": " + project.lastSync.message).join(" "));
      if (latest.current.agent.starting && !next.agent.starting) {
        setLive(next.agent.on ? "Qwen đang chạy. Hub sẽ tự sao lưu khi có thay đổi." : "Qwen không khởi chạy được: " + next.agent.error);
      }
      const lastBackup = next.backup.runs[0];
      if (latest.current.backup.running && !next.backup.running && lastBackup) {
        setLive(lastBackup.ok ? "Đã sao lưu xong. Git: " + lastBackup.git + "." : "Sao lưu có lỗi: " + lastBackup.error);
      }
      change(() => next);
      setLoaded(true);
      setError((now) => now?.offline ? null : now);
    } catch {
      setError({ text: "Không kết nối được với hub. Hãy kiểm tra lệnh python3 run.py còn đang chạy.", offline: true });
    } finally {
      refreshing.current = false;
      const busy = latest.current.backup.running || latest.current.agent.starting
        || latest.current.projects.some((project) => project.syncing);
      timer.current = setTimeout(refresh, busy ? 1500 : 20000);
    }
  }, [change]);

  const updateProject = useCallback(async (name, changes) => {
    patchProject(name, changes);
    try {
      await api("PUT", "/api/project", { name, ...changes });
      setError(null);
      return true;
    } catch (failure) {
      setError({ text: "Chưa lưu được thay đổi của " + name + ". " + failure.message });
      return false;
    }
  }, [patchProject]);

  const requestSync = useCallback(async (name) => {
    setError(null);
    try {
      await api("POST", "/api/sync", name ? { project: name } : { all: true });
      change((now) => ({
        ...now,
        projects: now.projects.map((project) => project.git && (name ? project.name === name : project.sync !== false)
          ? { ...project, syncing: true } : project),
      }));
      setLive(name ? "Đang đồng bộ " + name + "." : "Đang đồng bộ tất cả dự án.");
    } catch (failure) {
      setError({ text: "Không bắt đầu đồng bộ được. " + failure.message });
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(refresh, 800);
  }, [change, refresh]);

  const toggleAgent = useCallback(async (on) => {
    setError(null);
    try {
      await api("POST", "/api/agent", { on });
      change((now) => ({ ...now, agent: { ...now.agent, on: false, starting: on, error: "" } }));
      setLive(on ? "Đang khởi chạy Qwen." : "Đã dừng Qwen.");
    } catch (failure) {
      setError({ text: (on ? "Không khởi chạy được Qwen. " : "Không dừng được Qwen. ") + failure.message });
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(refresh, 800);
  }, [change, refresh]);

  const runBackup = useCallback(async () => {
    setError(null);
    try {
      await api("POST", "/api/backup", { run: true });
      change((now) => ({ ...now, backup: { ...now.backup, running: true } }));
      setLive("Đang sao lưu ngữ cảnh và lịch sử chat.");
    } catch (failure) {
      setError({ text: "Không bắt đầu sao lưu được. " + failure.message });
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(refresh, 800);
  }, [change, refresh]);

  const saveBackupSettings = useCallback(async (settings) => {
    try {
      await api("PUT", "/api/backup-settings", settings);
      change((now) => ({ ...now, backup: { ...now.backup, ...settings } }));
      setError(null);
      setLive("Đã lưu cài đặt sao lưu.");
      return true;
    } catch (failure) {
      setError({ text: "Chưa lưu được cài đặt sao lưu. " + failure.message });
      return false;
    }
  }, [change]);

  const saveSyncSettings = useCallback(async (settings) => {
    change((now) => ({ ...now, sync: { ...now.sync, ...settings } }));
    try {
      await api("PUT", "/api/sync-settings", settings);
      setError(null);
      setLive(settings.enabled ? "Tự động đồng bộ mỗi " + settings.minutes + " phút." : "Đã tắt tự động đồng bộ.");
    } catch (failure) {
      setError({ text: "Chưa lưu được cài đặt đồng bộ. " + failure.message });
    }
  }, [change]);

  useEffect(() => {
    const hash = () => {
      moved.current = true;
      setRoute(parseRoute());
    };
    const visible = () => { if (!document.hidden) refresh(); };
    addEventListener("hashchange", hash);
    document.addEventListener("visibilitychange", visible);
    refresh();
    return () => {
      removeEventListener("hashchange", hash);
      document.removeEventListener("visibilitychange", visible);
      clearTimeout(timer.current);
    };
  }, [refresh]);

  useEffect(() => {
    if (route.view === "system") {
      api("GET", "/api/system").then((answer) => setSystem(answer.result)).catch(() => {});
    }
    document.title = (route.view === "project" ? route.project : route.view === "file" ? route.file.split("/").pop() : titles[route.view]) + " · Local Hub";
    if (moved.current) {
      document.querySelector("main h1")?.focus({ preventScroll: true });
      scrollTo(0, 0);
    }
  }, [route]);

  // The list of backed-up files is read again after every backup.
  useEffect(() => {
    api("GET", "/api/backup/files").then((answer) => setCatalog(answer.result)).catch(() => {});
  }, [data.backup.lastBackup]);

  const { projects, sync, agent } = data;
  const syncing = projects.some((project) => project.syncing);
  const allBusy = syncing || !projects.some((project) => project.git && project.sync !== false);
  const section = route.view === "project" ? "projects"
    : route.view === "file" ? (route.file.split("/").length > 2 && !route.file.startsWith("_global/") ? "projects" : "backup")
    : route.view;
  const shown = route.view === "project" ? projects.find((project) => project.name === route.project) : null;
  const roundStatus = !loaded ? ""
    : syncing ? "Đang đồng bộ…"
    : !sync.enabled ? "Tự động đồng bộ đang tắt"
    : sync.lastRound ? "Đồng bộ gần nhất: " + timeAgo(sync.lastRound)
    : "Chưa chạy lượt đồng bộ nào";
  const nav = (view, href, icon, text, count) => html`
    <a class="nav-item" href=${href} aria-current=${section === view ? "page" : undefined}>
      ${icon}${text}${count ? html`<${Badge} color="gray" radius="full">${count}<//>` : null}
    </a>`;

  return html`
    <${Theme} appearance=${dark ? "dark" : "light"} accentColor="indigo" grayColor="slate" radius="medium">
      <a class="skip-link" href="#main" onClick=${(event) => {
        event.preventDefault();
        document.getElementById("main").focus();
      }}>Đến nội dung chính</a>
      <div class="shell">
        <aside class="sidebar">
          <a class="brand" href="#/">
            <span class="brand-mark" aria-hidden="true"><${ArchiveIcon} width="20" height="20" /></span>
            <span>
              <${Text} as="div" size="3" weight="bold">Local Hub<//>
              <${Text} as="div" size="1" color="gray"><small>Quản lý dự án trên máy</small><//>
            </span>
          </a>
          <nav class="nav-list" aria-label="Điều hướng chính">
            ${nav("home", "#/", html`<${DashboardIcon} />`, "Tổng quan")}
            ${nav("projects", "#/du-an", html`<${StackIcon} />`, "Dự án", loaded ? projects.length : 0)}
            ${nav("backup", "#/sao-luu", html`<${UploadIcon} />`, "Sao lưu")}
            ${nav("activity", "#/hoat-dong", html`<${ActivityLogIcon} />`, "Hoạt động")}
            ${nav("system", "#/he-thong", html`<${GearIcon} />`, "Hệ thống")}
          </nav>
          <div class="sidebar-foot">
            <${Text} as="p" size="1" color="gray" className="round-status" role="status">${roundStatus}<//>
            <${Button} className="qwen-side" variant=${agent.on ? "soft" : "surface"} color=${agent.on ? "green" : undefined}
              aria-disabled=${agent.starting || !agent.installed}
              title=${agent.installed ? "Model " + agent.model + " chạy qua Ollama trên máy này" : "Cần cài Ollama để chạy Qwen"}
              onClick=${() => { if (!agent.starting && agent.installed) toggleAgent(!agent.on); }}>
              ${agent.starting ? html`<${Spinner} />` : agent.on ? html`<${StopIcon} />` : html`<${PlayIcon} />`}
              ${agent.starting ? "Đang khởi chạy Qwen" : agent.on ? "Dừng Qwen" : "Khởi chạy Qwen"}
            <//>
            <${Button} aria-disabled=${allBusy} aria-label=${syncing ? "Đang đồng bộ" : "Đồng bộ tất cả"}
              onClick=${() => { if (!allBusy) requestSync(null); }}>
              ${syncing ? html`<${Spinner} />` : html`<${UpdateIcon} />`}
              <span>${syncing ? "Đang đồng bộ" : html`Đồng bộ<span class="sync-word"> tất cả</span>`}</span>
            <//>
          </div>
        </aside>
        <main id="main" tabIndex="-1">
          <${VisuallyHidden} role="status">${live}<//>
          ${error && html`
            <${Box} mb="5" maxWidth="1120px" mx="auto">
              <${Callout.Root} color="red" role="alert">
                <${Callout.Icon}><${ExclamationTriangleIcon} /><//>
                <${Callout.Text}>${error.text}<//>
              <//>
            <//>`}
          ${route.view === "home" && html`<${HomePage} data=${data} loaded=${loaded} onSync=${requestSync} onAgent=${toggleAgent} />`}
          ${(route.view === "projects" || (route.view === "project" && loaded && !shown)) && html`
            <${ProjectsPage} data=${data} loaded=${loaded} missing=${route.view === "project" ? route.project : null}
              onSync=${requestSync} onUpdate=${updateProject} announce=${setLive} />`}
          ${shown && html`
            <${ProjectPage} key=${shown.name} project=${shown} files=${catalog.files.filter((file) => file.project === shown.name)} onSync=${requestSync} onUpdate=${updateProject}
              announce=${setLive} showError=${showError} />`}
          ${route.view === "backup" && html`<${BackupPage} backup=${data.backup} agent=${data.agent} catalog=${catalog} loaded=${loaded} onRun=${runBackup}
              onSave=${saveBackupSettings} onAgent=${toggleAgent} announce=${setLive} />`}
          ${route.view === "file" && html`<${FilePage} key=${route.file} path=${route.file} files=${catalog.files} announce=${setLive} />`}
          ${route.view === "activity" && html`<${ActivityPage} data=${data} loaded=${loaded} />`}
          ${route.view === "system" && html`<${SystemPage} sync=${sync} system=${system} onSave=${saveSyncSettings} />`}
        </main>
      </div>
    <//>`;
}

createRoot(document.getElementById("root")).render(html`<${App} />`);
