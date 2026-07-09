// ---------- Upload modal ----------
const uploadSheetBtn = document.getElementById('uploadSheet');
const uploadModal = document.getElementById('uploadModal');
const closeBtn = document.getElementById('uploadModalClose');

uploadSheetBtn?.addEventListener('click', () => {
    if (uploadModal) uploadModal.style.display = 'flex';
});

closeBtn?.addEventListener('click', () => {
    if (uploadModal) uploadModal.style.display = 'none';
});

window.addEventListener('click', (event) => {
    if (uploadModal && event.target === uploadModal) {
        uploadModal.style.display = 'none';
    }
});

const fileInput = document.getElementById('file-input');
const fileNameDisp = document.getElementById('file-name');
fileInput?.addEventListener('change', () => {
    if (fileNameDisp && fileInput.files.length) {
        fileNameDisp.textContent = fileInput.files[0].name;
    }
});

// ---------- Algo preview workflow ----------
function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function setProcessSummary(message) {
    const summary = document.getElementById('processSummary');
    if (summary) summary.textContent = message;
}

function resetAlgoPreview(message = 'No processed algo preview yet.') {
    const container = document.getElementById('algoPreview');
    if (container) {
        container.innerHTML = `<div class="algo-empty">${escapeHtml(message)}</div>`;
    }
    const saveBtn = document.getElementById('saveAlgo');
    if (saveBtn) saveBtn.disabled = true;
}

function renderAlgoPreview(data) {
    const container = document.getElementById('algoPreview');
    if (!container) return;

    const rows = data.rows || [];
    if (!rows.length) {
        container.innerHTML = '<div class="algo-empty">No employees found.</div>';
        return;
    }

    const months = data.month_cols || [];
    const target = data.target_month || '';
    let head = '<th>Employee Code</th><th>Employee Name</th><th>Payroll</th><th>Consideration Month</th>';
    months.forEach(m => {
        const cls = (m === target) ? 'num algo-target' : 'num';
        head += `<th class="${cls}">${escapeHtml(m)}</th>`;
    });

    let body = '';
    rows.forEach(r => {
        let cells = `<td>${escapeHtml(r.emp_code)}</td>`
            + `<td>${escapeHtml(r.emp_name)}</td>`
            + `<td>${escapeHtml(r.payroll)}</td>`
            + `<td>${escapeHtml(r.consideration)}</td>`;
        months.forEach(m => {
            const val = (r.cells && r.cells[m]) ? r.cells[m] : '';
            const cls = (m === target) ? 'num algo-target' : 'num';
            cells += `<td class="${cls}">${escapeHtml(val)}</td>`;
        });
        body += `<tr>${cells}</tr>`;
    });

    container.innerHTML = `<table class="algo-grid"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

document.getElementById('processAlgo')?.addEventListener('click', () => {
    const processBtn = document.getElementById('processAlgo');
    const saveBtn = document.getElementById('saveAlgo');

    const year = document.getElementById('year')?.value || '';
    const month = document.getElementById('month')?.value || '';
    const percentage = document.getElementById('algoPercentage')?.value || '';
    const status = document.getElementById('statusFilter')?.value || 'Active';

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }
    if (percentage === '' || Number.isNaN(Number(percentage))) {
        alert('Please enter a valid algo percentage.');
        return;
    }

    const payload = { year, month, percentage, status };

    if (processBtn) processBtn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    setProcessSummary('Processing algo preview...');

    fetch('/admin/algo/process', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
        .then(async res => {
            const data = await res.json();
            if (!res.ok || !data.success) {
                throw new Error(data.message || 'Unable to process algo preview.');
            }
            return data;
        })
        .then(data => {
            renderAlgoPreview(data);
            setProcessSummary(`Preview ready: ${(data.rows || []).length} employees | Algo % : ${data.percentage} | Month: ${data.target_month}`);
            if (saveBtn) saveBtn.disabled = false;
        })
        .catch(err => {
            console.error('Process error:', err);
            resetAlgoPreview(err.message || 'Error processing algo preview.');
            setProcessSummary(err.message || 'Error processing algo preview.');
            alert(err.message || 'Error processing algo preview.');
        })
        .finally(() => {
            if (processBtn) processBtn.disabled = false;
        });
});

document.getElementById('clearAlgo')?.addEventListener('click', () => {
    ['year', 'month', 'algoPercentage'].forEach(id => {
        const field = document.getElementById(id);
        if (field) field.value = '';
    });
    resetAlgoPreview();
    setProcessSummary('Enter the inputs above and click Process to generate the algo preview.');
});

document.getElementById('saveAlgo')?.addEventListener('click', () => {
    alert('Algo save will be wired up with the calculation step.');
});

// View the full detailed log (server-rendered grid)
document.getElementById('viewFull')?.addEventListener('click', () => {
    const status = document.getElementById('statusFilter')?.value || 'Active';
    window.location.href = `/algo/view-full?status=${encodeURIComponent(status)}`;
});

// Download the detailed log as an Excel sheet
document.getElementById('downloadDetailedLog')?.addEventListener('click', () => {
    const status = document.getElementById('statusFilter')?.value || 'Active';
    window.location.href = `/algo/export-detailed?status=${encodeURIComponent(status)}`;
});
