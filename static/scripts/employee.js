function filterTable(colIndex) {
  const inputs = document.querySelectorAll('thead input');
  const rows = document.querySelectorAll('#employeeTable tbody tr');

  rows.forEach(row => {
    let match = true;
    inputs.forEach((input, i) => {
      const filter = input.value.toUpperCase();
      const cell = row.getElementsByTagName('td')[i + 1];
      if (filter && cell && !cell.innerText.toUpperCase().includes(filter)) {
        match = false;
      }
    });
    row.style.display = match ? '' : 'none';
  });
}

function toggleAll(source) {
  const checkboxes = document.querySelectorAll('input[name="selected[]"]');
  checkboxes.forEach(cb => cb.checked = source.checked);
}

function deleteSelected() {
  const selected = document.querySelectorAll('input[name="selected[]"]:checked');
  if (selected.length === 0) {
    alert("No employee selected for deletion.");
    return;
  }
  if (confirm("Are you sure you want to delete the selected employee(s)?")) {
    document.getElementById('deleteForm').submit();
  }
}

function openUpdateModal(emp) {
  const modal = document.getElementById('updateForm');
  modal.style.display = 'block';

  for (const key in emp) {
    const input = document.getElementById(`update_${key}`);
    if (input) {
      if (input.type === "date" && emp[key]) {
        try {
          const dateObj = new Date(emp[key]);
          const formatted = dateObj.toISOString().split("T")[0];
          input.value = formatted;
        } catch {
          input.value = emp[key];
        }
      } else {
        input.value = emp[key];
      }
    }
  }
}

// Close modal if clicked outside the form
window.onclick = function(event) {
  const updateModal = document.getElementById('updateForm');
  const addModal = document.getElementById('addForm');
  if (event.target === updateModal) {
    updateModal.style.display = 'none';
  }
  if (event.target === addModal) {
    addModal.style.display = 'none';
  }
};
