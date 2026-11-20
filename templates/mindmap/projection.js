(() => {
  "use strict";

  const dataElement = document.getElementById("autotest-data");
  const data = JSON.parse(dataElement.textContent);
  const root = document.getElementById("mindmap-root");
  const tree = document.getElementById("mindmap-tree");
  const detail = document.getElementById("detail-panel");
  const search = document.getElementById("search-input");
  const priority = document.getElementById("priority-filter");
  const status = document.getElementById("status-filter");
  const moduleFilter = document.getElementById("module-filter");
  const layerFilter = document.getElementById("layer-filter");
  const collapseAll = document.getElementById("collapse-all");
  const expandAll = document.getElementById("expand-all");
  const resetFilters = document.getElementById("reset-filters");
  const caseCount = document.getElementById("case-count");
  const generatedAt = document.getElementById("generated-at");
  const documentStatus = document.getElementById("document-status");
  const caseNodes = [];
  let collapsed = false;
  let selectedId = null;

  function element(tagName, className, text) {
    const node = document.createElement(tagName);
    if (className) {
      node.className = className;
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function addOption(select, value, label) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.appendChild(option);
  }

  function unique(values) {
    return Array.from(new Set(values.filter(Boolean))).sort((a, b) =>
      String(a).localeCompare(String(b))
    );
  }

  function dimensionValue(testCase) {
    const values = unique(testCase.dimensions || []);
    return values.length ? values.join(" + ") : "(none)";
  }

  function searchText(testCase) {
    return [
      testCase.id,
      testCase.title,
      testCase.module,
      testCase.layer,
      testCase.target_object && testCase.target_object.type,
      testCase.target_object && testCase.target_object.identifier,
      ...(testCase.preconditions || []),
      ...(testCase.actions || []),
      ...(testCase.success_criteria || []),
    ]
      .filter(Boolean)
      .join("\n")
      .toLocaleLowerCase();
  }

  function groupedCases() {
    const groups = new Map();
    for (const testCase of data.test_cases) {
      const target = testCase.target_object || {};
      const key = JSON.stringify([
        testCase.module || "",
        testCase.layer || "",
        target.type || "",
        target.identifier || "",
        dimensionValue(testCase),
      ]);
      if (!groups.has(key)) {
        groups.set(key, {
          module: testCase.module || "(no module)",
          layer: testCase.layer || "(no layer)",
          target: target.identifier || "(no object)",
          dimension: dimensionValue(testCase),
          cases: [],
        });
      }
      groups.get(key).cases.push(testCase);
    }
    return Array.from(groups.values()).sort((left, right) =>
      JSON.stringify(left).localeCompare(JSON.stringify(right))
    );
  }

  function createCaseNode(testCase) {
    const node = element("div", "case-node");
    node.dataset.caseId = testCase.id;
    node.tabIndex = 0;
    node.setAttribute("role", "button");
    node.setAttribute("aria-label", "Open case " + testCase.id);
    node.appendChild(element("span", "case-id", testCase.id));
    node.appendChild(element("span", "case-title", testCase.title));
    const meta = element("span", "case-meta");
    meta.appendChild(element("span", "", testCase.priority || "unknown priority"));
    meta.appendChild(element("span", "", testCase.automation_status || "unknown status"));
    node.appendChild(meta);
    node.dataset.search = searchText(testCase);
    node.addEventListener("click", () => openCase(testCase.id, true));
    node.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openCase(testCase.id, true);
      }
    });
    caseNodes.push(node);
    return node;
  }

  function renderTree() {
    tree.replaceChildren();
    for (const group of groupedCases()) {
      const section = element("section", "group");
      const title = element(
        "h2",
        "group-title",
        [group.module, group.layer, group.target, group.dimension].join(" / ")
      );
      section.appendChild(title);
      const list = element("div", "case-list");
      for (const testCase of group.cases) {
        list.appendChild(createCaseNode(testCase));
      }
      section.appendChild(list);
      tree.appendChild(section);
    }
    if (!data.test_cases.length) {
      tree.appendChild(element("p", "empty-detail", "No test cases in this draft."));
    }
  }

  function listSection(title, values, ordered) {
    if (!Array.isArray(values) || !values.length) {
      return null;
    }
    const section = element("section", "detail-section");
    section.appendChild(element("h3", "", title));
    const list = element(ordered ? "ol" : "ul");
    for (const value of values) {
      list.appendChild(element("li", "", value));
    }
    section.appendChild(list);
    return section;
  }

  function textSection(title, value) {
    if (value === null || value === undefined || value === "") {
      return null;
    }
    const section = element("section", "detail-section");
    section.appendChild(element("h3", "", title));
    section.appendChild(element("p", "", value));
    return section;
  }

  function appendDetailSection(section) {
    if (section) {
      detail.appendChild(section);
    }
  }

  function renderDetail(testCase) {
    detail.replaceChildren();
    detail.appendChild(element("h2", "detail-title", testCase.title));
    appendDetailSection(textSection("Case ID", testCase.id));
    appendDetailSection(textSection("Module", testCase.module));
    appendDetailSection(textSection("Layer", testCase.layer));
    appendDetailSection(textSection("Priority", testCase.priority));
    appendDetailSection(textSection("Automation status", testCase.automation_status));
    const target = testCase.target_object || {};
    appendDetailSection(textSection("Target object", target.identifier));
    appendDetailSection(listSection("Preconditions", testCase.preconditions, false));
    appendDetailSection(listSection("Actions", testCase.actions, true));
    appendDetailSection(listSection("Success criteria", testCase.success_criteria, true));
    appendDetailSection(textSection("Preconditions note", testCase.preconditions_note));
    if (testCase.routing) {
      const routingText = Object.keys(testCase.routing)
        .map((key) => key + "=" + String(testCase.routing[key]))
        .join("; ");
      appendDetailSection(textSection("Routing", routingText));
    }
  }

  function openCase(caseId, updateHash) {
    const testCase = data.test_cases.find((item) => item.id === caseId);
    if (!testCase) {
      return;
    }
    selectedId = caseId;
    for (const node of caseNodes) {
      node.classList.toggle("selected", node.dataset.caseId === caseId);
    }
    renderDetail(testCase);
    if (updateHash) {
      window.history.replaceState(null, "", "#case=" + encodeURIComponent(caseId));
    }
  }

  function applyFilters() {
    const query = search.value.trim().toLocaleLowerCase();
    for (const node of caseNodes) {
      const testCase = data.test_cases.find((item) => item.id === node.dataset.caseId);
      const matches =
        !collapsed &&
        (!query || node.dataset.search.includes(query)) &&
        (!priority.value || testCase.priority === priority.value) &&
        (!status.value || testCase.automation_status === status.value) &&
        (!moduleFilter.value || testCase.module === moduleFilter.value) &&
        (!layerFilter.value || testCase.layer === layerFilter.value);
      node.hidden = !matches;
    }
    const visible = caseNodes.filter((node) => !node.hidden).length;
    caseCount.textContent =
      String(visible) + " of " + String(caseNodes.length) + " cases visible";
  }

  function clearFilters() {
    search.value = "";
    priority.value = "";
    status.value = "";
    moduleFilter.value = "";
    layerFilter.value = "";
    collapsed = false;
    applyFilters();
  }

  function initialiseControls() {
    addOption(priority, "", "All priorities");
    addOption(status, "", "All automation states");
    addOption(moduleFilter, "", "All modules");
    addOption(layerFilter, "", "All layers");
    for (const value of unique(data.test_cases.map((item) => item.priority))) {
      addOption(priority, value, value);
    }
    for (const value of unique(data.test_cases.map((item) => item.automation_status))) {
      addOption(status, value, value);
    }
    for (const value of unique(data.test_cases.map((item) => item.module))) {
      addOption(moduleFilter, value, value);
    }
    for (const value of unique(data.test_cases.map((item) => item.layer))) {
      addOption(layerFilter, value, value);
    }
    documentStatus.textContent =
      data.document_status + " / " + data.validation_mode;
    generatedAt.textContent = "Generated " + data.generated_at;
    document.title = (data.project && data.project.name
      ? data.project.name + " - "
      : "") + "Test case mind map";
  }

  function initialiseEvents() {
    search.addEventListener("input", applyFilters);
    for (const control of [priority, status, moduleFilter, layerFilter]) {
      control.addEventListener("change", applyFilters);
    }
    collapseAll.addEventListener("click", () => {
      collapsed = true;
      applyFilters();
    });
    expandAll.addEventListener("click", () => {
      collapsed = false;
      applyFilters();
    });
    resetFilters.addEventListener("click", clearFilters);
    document.addEventListener("keydown", (event) => {
      const target = event.target;
      const editing =
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement;
      if (event.key === "/" && !editing) {
        event.preventDefault();
        search.focus();
        return;
      }
      if (event.key === "Escape") {
        clearFilters();
        search.focus();
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        const visible = caseNodes.filter((node) => !node.hidden);
        if (!visible.length) {
          return;
        }
        event.preventDefault();
        const index = visible.findIndex((node) => node.dataset.caseId === selectedId);
        const delta = event.key === "ArrowDown" ? 1 : -1;
        const nextIndex = Math.max(0, Math.min(visible.length - 1, index + delta));
        openCase(visible[nextIndex].dataset.caseId, true);
        visible[nextIndex].focus();
      }
    });
  }

  renderTree();
  initialiseControls();
  initialiseEvents();
  applyFilters();
  const hashMatch = /^#case=(.+)$/.exec(window.location.hash);
  if (hashMatch) {
    openCase(decodeURIComponent(hashMatch[1]), false);
  }
  root.dataset.ready = "true";
})();
