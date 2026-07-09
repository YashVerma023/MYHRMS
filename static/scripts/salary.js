// Open upload modal
document.getElementById('uploadSheet').addEventListener('click', () => {
    document.getElementById('uploadModal').style.display = 'block';
});

// Close modal when clicking on close button
document.querySelector('.close').addEventListener('click', () => {
    document.getElementById('uploadModal').style.display = 'none';
});

// Close modal when clicking outside the modal content
window.onclick = function (event) {
    const modal = document.getElementById('uploadModal');
    if (event.target === modal) {
        modal.style.display = 'none';
    }
};

// Display salary preview table for selected year and month
document.getElementById('displayData').addEventListener('click', () => {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;

    console.log("Year:", year, "Month:", month);

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }

    fetch(`/salary/preview?year=${year}&month=${month}`)
        .then(res => res.json())
        .then(data => {
            const tableBody = document.querySelector('#salaryPreviewTable tbody');
            tableBody.innerHTML = '';
            data.forEach(row => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td>${row.emp_code}</td>
                    <td>${row.emp_name}</td>
                    <td>${row.company}</td>
                    <td>${row.incentive}</td>
                    <td>${row.algo}</td>
                    <td>${row.base_salary}</td>
                    <td>${row.final_salary}</td>
                `;
                tableBody.appendChild(tr);
            });
        });
});

// Redirect to full salary view page with query params
document.getElementById('viewFull').addEventListener('click', () => {
    const year = document.getElementById('year').value;
    const month = document.getElementById('month').value;

    if (!year || !month) {
        alert('Please select both year and month.');
        return;
    }

    window.location.href = `/salary/view-full?year=${year}&month=${month}`;
});

// Upload salary file via POST
document.getElementById('uploadForm').addEventListener('submit', function (e) {
    e.preventDefault();

    const formData = new FormData(this);

    fetch('/admin/salary/upload', {
        method: 'POST',
        body: formData
    })
        .then(res => res.json())
        .then(data => {
            alert(data.message || 'Upload successful');
            document.getElementById('uploadModal').style.display = 'none';
        })
        .catch(err => {
            console.error('Upload error:', err);
            alert('Error uploading file.');
        });
});
