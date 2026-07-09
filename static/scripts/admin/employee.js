// Employee Management JavaScript for Admin

// Combined search filtering
document.addEventListener('DOMContentLoaded', function () {
  const table = document.querySelector('.table-drag-wrapper .employee-table');
  if (!table) return;

  const globalSearch = document.getElementById('globalSearch');
  const viewFilter = document.getElementById('viewFilter');
  const statusFilter = document.getElementById('statusFilter');
  const searchBy = document.getElementById('searchBy');
  const searchValue = document.getElementById('searchValue');
  const columnSearchInputs = document.querySelectorAll('.column-search');
  const tbody = table.tBodies[0];

  function applyFilters() {
    const userTermRaw = (searchValue && searchValue.value) || (globalSearch && globalSearch.value) || '';
    const globalTerm = (userTermRaw || '').trim().toLowerCase();
    const viewTerm = viewFilter.value; // 'all' or 'selected'
    const statusTerm = statusFilter.value; // 'Active', 'Inactive', or 'all'
    const searchByKey = (searchBy && searchBy.value) || 'all';

    Array.from(tbody.rows).forEach(tr => {
      if (tr.classList.contains('no-records')) return;

      const cells = Array.from(tr.cells);
      const rowText = cells.map(c => c.textContent.toLowerCase()).join(' ');
      const isChecked = tr.querySelector('input[type="checkbox"]').checked;

      const rowStatus = (tr.dataset.status || '').trim().toLowerCase();

      // 1. Global / header filter
      let show = true;
      if (globalTerm) {
        if (searchByKey && searchByKey !== 'all') {
          // Find column index based on EMP_COLUMNS (provided by template)
          const cols = (window.EMP_COLUMNS || []);
          const idx = cols.indexOf(searchByKey);
          if (idx !== -1) {
            const cellIndex = idx + 1; // +1 for checkbox
            const cellContent = (cells[cellIndex]?.textContent || '').toLowerCase();
            if (!cellContent.includes(globalTerm)) show = false;
          } else {
            // fallback to searching entire row
            if (!rowText.includes(globalTerm)) show = false;
          }
        } else {
          if (!rowText.includes(globalTerm)) show = false;
        }
      }

      // 2. View filter (Selected)
      if (show && viewTerm === 'selected') {
        if (!isChecked) show = false;
      }

      // 3. Status filter
      if (show && statusTerm !== 'all') {
        if (rowStatus !== statusTerm.toLowerCase()) {
          show = false;
        }
      }

      // 4. Column filters (AND logic)
      if (show) {
        const columnTerms = Array.from(columnSearchInputs).map(i => ({
          index: parseInt(i.dataset.column) + 1, // +1 for checkbox column
          term: (i.value || '').trim().toLowerCase()
        }));
        for (const col of columnTerms) {
          if (!col.term) continue;
          const cellContent = (cells[col.index]?.textContent || '').toLowerCase();
          if (!cellContent.includes(col.term)) {
            show = false;
            break;
          }
        }
      }

      tr.style.display = show ? '' : 'none';
    });
  }

  // Debounce helper
  function debounce(fn, delay) {
    let t;
    return function () {
      const args = arguments;
      clearTimeout(t);
      t = setTimeout(() => fn.apply(null, args), delay);
    };
  }

  if (globalSearch) globalSearch.addEventListener('input', debounce(applyFilters, 200));
  if (searchValue) searchValue.addEventListener('input', debounce(applyFilters, 200));
  columnSearchInputs.forEach(inp => inp.addEventListener('input', debounce(applyFilters, 200)));
  if (searchBy) searchBy.addEventListener('change', function () {
    if (searchValue) {
      // update placeholder to be contextual
      const label = searchBy.options[searchBy.selectedIndex].text;
      searchValue.placeholder = label === 'All Fields' ? 'Search across all fields...' : `Search ${label}...`;
    }
    applyFilters();
  });
  if (viewFilter) viewFilter.addEventListener('change', applyFilters);
  if (statusFilter) statusFilter.addEventListener('change', applyFilters);
  window.applyEmployeeFilters = applyFilters;

  if (typeof window.initSharedDragScroll === 'function') {
    window.initSharedDragScroll();
  }
});

// Checkbox toggle all
function toggleAll(master) {
  document.querySelectorAll('.table-drag-wrapper .employee-table tbody input[type="checkbox"]').forEach(cb => {
    cb.checked = master.checked;
  });
}
window.toggleAll = toggleAll;

// Delete selected employees
function deleteSelected() {
  const form = document.getElementById('deleteForm');
  // Need to collect selected checkboxes from the table
  const selected = document.querySelectorAll('.table-drag-wrapper .employee-table tbody input[name="selected[]"]:checked');
  if (!selected || selected.length === 0) {
    alert("Please select at least one employee to delete.");
    return;
  }
  if (confirm(`Delete ${selected.length} selected record(s)? This cannot be undone.`)) {
    // Inject inputs into the hidden form and submit
    form.innerHTML = '';
    selected.forEach(cb => {
      const hidden = document.createElement('input');
      hidden.type = 'hidden';
      hidden.name = 'selected[]';
      hidden.value = cb.value;
      form.appendChild(hidden);
    });
    form.submit();
  }
}
window.deleteSelected = deleteSelected;

// Open side panel and populate with employee data
function openUpdateModal(emp) {
  // Populate all fields dynamically
  Object.keys(emp).forEach(f => {
    const el = document.getElementById('update_' + f);
    if (el) {
      let value = (emp[f] == null ? '' : emp[f]);
      // If it's a date field coming from JSON as YYYY-MM-DD, just set it
      // The browser date input expects YYYY-MM-DD
      el.value = value;
    }
  });

  document.getElementById('original_emp_code').value = emp.emp_code || '';

  document.getElementById('updateSidePanel').classList.add('active');
  document.getElementById('sidePanelOverlay').classList.add('active');
}
window.openUpdateModal = openUpdateModal;

// Attach click handlers to update buttons
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('.js-open-update').forEach(function (btn) {
    try {
      const data = JSON.parse(btn.dataset.emp);
      btn.addEventListener('click', function () {
        openUpdateModal(data);
      });
    } catch (e) {
      console.error('Invalid employee JSON on button:', e);
    }
  });
});

// Side panel toggle helpers
function closeSidePanel() {
  document.getElementById('updateSidePanel').classList.remove('active');
  document.getElementById('sidePanelOverlay').classList.remove('active');
}
window.closeSidePanel = closeSidePanel;

// Close side panel/modals on Escape key
document.addEventListener('keydown', function (e) {
  if (e.key === 'Escape') {
    closeSidePanel();
    document.querySelectorAll('.modal-overlay').forEach(modal => {
      modal.style.display = 'none';
    });
  }
});
