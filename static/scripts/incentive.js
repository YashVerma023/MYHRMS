const uploadSheetBtn = document.getElementById('uploadSheet');
const uploadModal = document.getElementById('uploadModal');
const closeBtn = document.getElementById('uploadModalClose');

// Open upload modal
uploadSheetBtn?.addEventListener('click', () => {
    if (uploadModal) {
        uploadModal.style.display = 'block';
    }
});

// Close modal when clicking on close button
closeBtn?.addEventListener('click', () => {
    if (uploadModal) {
        uploadModal.style.display = 'none';
    }
});

// Close modal when clicking outside the modal content
window.onclick = function (event) {
    if (uploadModal && event.target === uploadModal) {
        uploadModal.style.display = 'none';
    }
};

let processedIncentivePayload = null;

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function formatAmount(value) {
    const number = Number(value || 0);
    return `Rs. ${number.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function formatDeductionAmount(value) {
    const number = Number(value || 0);
    return number > 0 ? `- ${formatAmount(number)}` : formatAmount(number);
}

function valueTone(value, kind, content) {
    return `<span class="value-tone js-value-tone" data-tone-kind="${escapeHtml(kind)}" data-tone-value="${escapeHtml(value ?? 0)}">${content}</span>`;
}

function isIncompletePolicy(policy) {
    const normalizedPolicy = String(policy || '').trim().toLowerCase();
    return normalizedPolicy.includes('3 month') && normalizedPolicy.includes('not completed');
}

const monthNames = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December'
];

function selectedIncentivePeriod(year, month) {
    const yearValue = Number(year);
    const monthIndex = monthNames.indexOf(month);
    if (!Number.isInteger(yearValue) || monthIndex === -1) {
        return null;
    }
    return { year: yearValue, month: monthIndex + 1 };
}

function futureIncentivePeriodMessage() {
    const currentYear = Number(document.body?.dataset.currentYear || 0);
    const currentMonth = Number(document.body?.dataset.currentMonth || 0);
    const currentMonthLabel = monthNames[currentMonth - 1] || 'the current month';
    return `Incentive calculation is available only for the current month and previous months. Please choose ${currentMonthLabel} ${currentYear} or an earlier period.`;
}

function isFutureIncentiveSelection(year, month) {
    const selected = selectedIncentivePeriod(year, month);
    const currentYear = Number(document.body?.dataset.currentYear || 0);
    const currentMonth = Number(document.body?.dataset.currentMonth || 0);
    if (!selected || !currentYear || !currentMonth) {
        return false;
    }
    if (selected.year !== currentYear) {
        return selected.year > currentYear;
    }
    return selected.month > currentMonth;
}

function updateIncentiveMonthHeaders(month) {
    const selectedIndex = monthNames.indexOf(month);
    const previousHeader = document.getElementById('previousIncentiveHeader');
    const carryHeader = document.getElementById('carryForwardHeader');
    if (selectedIndex === -1) return;

    if (previousHeader) {
        previousHeader.textContent = `Previous Incentive(${monthNames[(selectedIndex + 11) % 12]})`;
    }
    if (carryHeader) {
        carryHeader.textContent = `Carry Forward(${monthNames[(selectedIndex + 1) % 12]})`;
    }
}

function setProcessSummary(message) {
    const summary = document.getElementById('processSummary');
    if (summary) summary.textContent = message;
}

function resetProcessedPreview(message = 'Enter an incentive percentage and click Process to generate the calculated preview.') {
    const tableBody = document.querySelector('#incentivePreviewTable tbody');
    const saveBtn = document.getElementById('saveIncentive');

    processedIncentivePayload = null;
    if (saveBtn) saveBtn.disabled = true;
    setProcessSummary(message);

    if (tableBody) {
        tableBody.innerHTML = `
            <tr>
                <td colspan="18" style="text-align: center; padding: 3rem; color: var(--text-muted);">
                    No processed incentive preview yet.
                </td>
            </tr>
        `;
    }
}

function renderProcessedPreview(data) {
    const tableBody = document.querySelector('#incentivePreviewTable tbody');
    const saveBtn = document.getElementById('saveIncentive');
    if (!tableBody) return;

    tableBody.innerHTML = '';
    if (!data.rows?.length) {
        tableBody.innerHTML = `
            <tr>
                <td colspan="18" style="text-align: center; padding: 3rem; color: var(--text-muted);">
                    No active employees found for the selected period.
                </td>
            </tr>
        `;
        if (saveBtn) saveBtn.disabled = true;
        processedIncentivePayload = null;
        return;
    }

    data.rows.forEach(row => {
        const tr = document.createElement('tr');
        const incompletePolicy = isIncompletePolicy(row.policy);
        if (incompletePolicy) {
            tr.classList.add('pending-policy-row');
        }
        tr.innerHTML = `
            <td>${escapeHtml(row.emp_code)}</td>
            <td>${escapeHtml(row.emp_name)}</td>
            <td>${escapeHtml(row.payroll || '-')}</td>
            <td>${escapeHtml(row.doj || '-')}</td>
            <td class="${incompletePolicy ? 'pending-policy-cell' : ''}">${escapeHtml(row.policy || '-')}</td>
            <td>${escapeHtml(row.input_percentage)}%</td>
            <td>${escapeHtml(row.rounded_percentage)}%</td>
            <td class="amount-cell">${valueTone(row.incentive_amount ?? 0, 'amount', formatAmount(row.incentive_amount))}</td>
            <td>${valueTone(row.red_dot_month ?? 0, 'alert', escapeHtml(row.red_dot_month ?? 0))}</td>
            <td class="deduction-cell">${valueTone(row.red_dot_deduction_amount ?? 0, 'deduction', formatDeductionAmount(row.red_dot_deduction_amount))}</td>
            <td>${valueTone(row.absent_days ?? 0, 'alert', escapeHtml(row.absent_days ?? 0))}</td>
            <td>${valueTone(row.absent_days_gt_1_5 ?? 0, 'alert', escapeHtml(row.absent_days_gt_1_5 ?? 0))}</td>
            <td class="deduction-cell">${valueTone(row.incentive_deduction_excess_leave ?? 0, 'deduction', formatDeductionAmount(row.incentive_deduction_excess_leave))}</td>
            <td class="amount-cell">${formatAmount(row.previous_incentive_carry_forward)}</td>
            <td class="amount-cell">${valueTone(row.final_bonus_amount ?? 0, 'amount', formatAmount(row.final_bonus_amount))}</td>
            <td>${escapeHtml(row.nism_certificate || 'No')}</td>
            <td class="amount-cell">${valueTone(row.amount_to_disburse ?? 0, 'amount', formatAmount(row.amount_to_disburse))}</td>
            <td class="amount-cell">${valueTone(row.carry_forward_for_month ?? 0, 'amount', formatAmount(row.carry_forward_for_month))}</td>
        `;
        tableBody.appendChild(tr);
    });
    if (window.applyIncentiveValueTones) window.applyIncentiveValueTones(tableBody);

    const totalRedDotDeduction = data.rows.reduce((total, row) => total + Number(row.red_dot_deduction_amount || 0), 0);
    const totalExcessLeaveDeduction = data.rows.reduce((total, row) => total + Number(row.incentive_deduction_excess_leave || 0), 0);
    setProcessSummary(
        `Preview ready: ${data.rows.length} employees | Rounded percentage: ${data.rounded_percentage}% | Working days: ${data.working_days} | Incentive amount: ${formatAmount(data.incentive_amount)} | Red dot deduction: ${formatAmount(totalRedDotDeduction)} | Excess leave deduction: ${formatAmount(totalExcessLeaveDeduction)}`
    );
    if (saveBtn) saveBtn.disabled = false;
}

// Process incentive percentage and build calculated backend preview
document.getElementById('processIncentive')?.addEventListener('click', () => {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;
    const percentage = document.getElementById('incentivePercentage').value;
    const workingDays = document.getElementById('workingDays').value;
    const department = document.getElementById('departmentFilter')?.value || 'all';
    const processBtn = document.getElementById('processIncentive');
    const saveBtn = document.getElementById('saveIncentive');

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }

    if (percentage === '' || Number.isNaN(Number(percentage))) {
        alert('Please enter a valid incentive percentage.');
        return;
    }

    if (workingDays === '' || Number.isNaN(Number(workingDays)) || Number(workingDays) <= 0) {
        alert('Please enter a valid number of working days.');
        return;
    }
    if (isFutureIncentiveSelection(year, month)) {
        const message = futureIncentivePeriodMessage();
        resetProcessedPreview(message);
        alert(message);
        return;
    }

    updateIncentiveMonthHeaders(month);
    // department scopes the calculation to a single department (or all)
    processedIncentivePayload = { year, month, percentage, working_days: workingDays, department };
    if (processBtn) processBtn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    setProcessSummary('Processing incentive preview...');

    fetch('/admin/incentive/process-percentage', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(processedIncentivePayload)
    })
        .then(async res => {
            const data = await res.json();
            if (!res.ok || !data.success) {
                throw new Error(data.message || 'Unable to process incentive preview.');
            }
            return data;
        })
        .then(data => {
            renderProcessedPreview(data);
        })
        .catch(err => {
            console.error('Process error:', err);
            processedIncentivePayload = null;
            setProcessSummary(err.message || 'Error processing incentive preview.');
            alert(err.message || 'Error processing incentive preview.');
        })
        .finally(() => {
            if (processBtn) processBtn.disabled = false;
        });
});

document.getElementById('clearIncentive')?.addEventListener('click', () => {
    ['incentivePercentage', 'workingDays'].forEach(id => {
        const field = document.getElementById(id);
        if (field) field.value = '';
    });
    resetProcessedPreview('Inputs cleared.');
});

// Save processed incentive percentage into the detailed log
document.getElementById('saveIncentive')?.addEventListener('click', () => {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;
    const percentage = document.getElementById('incentivePercentage').value;
    const workingDays = document.getElementById('workingDays').value;
    const saveBtn = document.getElementById('saveIncentive');

    if (isFutureIncentiveSelection(year, month)) {
        const message = futureIncentivePeriodMessage();
        resetProcessedPreview(message);
        alert(message);
        return;
    }

    if (!processedIncentivePayload || processedIncentivePayload.year !== year || processedIncentivePayload.month !== month || processedIncentivePayload.percentage !== percentage || processedIncentivePayload.working_days !== workingDays) {
        alert('Please process the current percentage before saving.');
        return;
    }

    if (saveBtn) saveBtn.disabled = true;
    setProcessSummary('Saving processed incentive data...');

    fetch('/admin/incentive/save-percentage', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(processedIncentivePayload)
    })
        .then(async res => {
            const data = await res.json();
            if (!res.ok || !data.success) {
                throw new Error(data.message || 'Unable to save incentive data.');
            }
            return data;
        })
        .then(data => {
            alert(data.message || 'Incentive data saved successfully.');
            if (data.redirect_url) {
                window.location.href = data.redirect_url;
            }
        })
        .catch(err => {
            console.error('Save error:', err);
            setProcessSummary(err.message || 'Error saving incentive data.');
            alert(err.message || 'Error saving incentive data.');
            if (saveBtn) saveBtn.disabled = false;
        });
});

// Redirect to full incentive view page with query params
document.getElementById('viewFull')?.addEventListener('click', () => {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }

    const department = document.getElementById('departmentFilter')?.value || 'all';
    window.location.href = `/incentive/view-full?year=${encodeURIComponent(year)}&month=${encodeURIComponent(month)}&department=${encodeURIComponent(department)}`;
});

document.getElementById('downloadDetailedLog')?.addEventListener('click', () => {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }

    const modal = document.getElementById('downloadOptionsModal');
    if (modal) {
        modal.style.display = 'flex';
    }
});

function downloadDetailedLog(scope) {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }

    // Only export the employees matching the selected status filter (default Active).
    const status = document.getElementById('downloadStatusFilter')?.value || 'Active';
    // Scope the export to the selected department (or all).
    const department = document.getElementById('departmentFilter')?.value || 'all';
    window.location.href = `/incentive/export-detailed?year=${encodeURIComponent(year)}&month=${encodeURIComponent(month)}&scope=${scope}&status=${encodeURIComponent(status)}&department=${encodeURIComponent(department)}`;
}

document.getElementById('downloadFromCurrentMonth')?.addEventListener('click', () => {
    document.getElementById('downloadOptionsModal').style.display = 'none';
    downloadDetailedLog('from_current');
});

document.getElementById('downloadCurrentMonthOnly')?.addEventListener('click', () => {
    document.getElementById('downloadOptionsModal').style.display = 'none';
    downloadDetailedLog('current');
});

document.getElementById('closeDownloadOptions')?.addEventListener('click', () => {
    document.getElementById('downloadOptionsModal').style.display = 'none';
});

document.getElementById('downloadOptionsModal')?.addEventListener('click', event => {
    if (event.target.id === 'downloadOptionsModal') {
        event.target.style.display = 'none';
    }
});

// Upload incentive file via POST
document.getElementById('uploadForm')?.addEventListener('submit', function (e) {
    e.preventDefault();

    const formData = new FormData(this);
    const selectedYear = document.getElementById('year')?.value || '';
    const selectedMonth = document.getElementById('month')?.value || '';
    if (selectedYear) formData.append('year', selectedYear);
    if (selectedMonth) formData.append('month', selectedMonth);

    // Optional debug
    for (let key of formData.keys()) {
        console.log('FormData key:', key);
    }

    fetch('/admin/incentive/upload', {
        method: 'POST',
        body: formData
    })
        .then(async res => {
            const data = await res.json();
            if (!res.ok) {
                throw new Error(data.message || 'Upload failed');
            }
            return data;
        })
        .then(data => {
            alert(data.message || 'Upload successful');
            document.getElementById('uploadModal').style.display = 'none';
            const yearField = document.getElementById('year');
            const monthField = document.getElementById('month');
            const redirectYear = data.year || selectedYear || yearField?.value || '';
            const redirectMonth = data.month || selectedMonth || monthField?.value || '';
            if (yearField && redirectYear) yearField.value = String(redirectYear);
            if (monthField && redirectMonth) monthField.value = redirectMonth;
            if (redirectYear && redirectMonth) {
                window.location.href = `/incentive/view-full?year=${encodeURIComponent(redirectYear)}&month=${encodeURIComponent(redirectMonth)}`;
                return;
            }
            window.location.href = '/incentive/view-full';
        })
        .catch(err => {
            console.error('Upload error:', err);
            alert(err.message || 'Error uploading file.');
        });
});
