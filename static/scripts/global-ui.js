// Shared UI helpers for sidebar, modals, and toasts
function goBack() {
  if (window.history.length > 1) {
    window.history.back();
  } else {
    // Get role from body data-role attribute
    const role = document.body.getAttribute('data-role') || 'user';
    window.location.href = `/${role}/dashboard`;
  }
}

function toggleSidebar() {
  const sidebar = document.getElementById('sidebar');
  const overlay = document.getElementById('sidebar-overlay');
  if (!sidebar) return;
  sidebar.classList.toggle('active');
  if (overlay) overlay.classList.toggle('active');
}

function normalizeSidebarPath(href) {
  if (!href) return '';
  try {
    return new URL(href, window.location.origin).pathname.toLowerCase();
  } catch (err) {
    return String(href).toLowerCase();
  }
}

function buildSidebarLink(item, currentPath) {
  return syncSidebarLink(document.createElement('a'), item, currentPath);
}

function syncSidebarLink(link, item, currentPath) {
  link.href = item.href;
  link.className = 'nav-link';
  if ((item.activePrefixes || []).some(prefix => currentPath.startsWith(prefix))) {
    link.classList.add('active');
  }
  link.innerHTML = `
    <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
      <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="${item.icon}"></path>
    </svg>
    ${item.label}
  `;
  return link;
}

function stabilizeSidebar() {
  const role = (document.body.getAttribute('data-role') || '').trim().toLowerCase();
  const sidebar = document.getElementById('sidebar');
  const nav = sidebar?.querySelector('nav');
  if (!nav || !['admin', 'manager', 'user'].includes(role)) return;
  const currentPath = window.location.pathname.toLowerCase();

  const configs = {
    admin: [
      {
        href: '/dashboard',
        label: 'Dashboard',
        icon: 'M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6',
        activePrefixes: ['/dashboard']
      },
      {
        href: '/employee',
        label: 'Employees',
        icon: 'M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z',
        activePrefixes: ['/employee', '/doj', '/status', '/admin/user']
      },
      {
        href: '/attendance',
        label: 'Attendance',
        icon: 'M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z',
        activePrefixes: ['/attendance', '/admin/today_attendance']
      },
      {
        href: '/leave',
        label: 'Leave',
        icon: 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z',
        activePrefixes: ['/leave']
      },
      {
        href: '/incentive',
        label: 'Incentive',
        icon: 'M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1',
        activePrefixes: ['/incentive']
      },
      {
        href: '/manage_requests',
        label: 'Requests',
        icon: 'M7 8h10M7 12h4m1 8l-4-4H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-3l-4 4z',
        activePrefixes: ['/manage_requests']
      }
    ],
    manager: [
      {
        href: '/dashboard',
        label: 'Dashboard',
        icon: 'M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6',
        activePrefixes: ['/dashboard']
      },
      {
        href: '/employee',
        label: 'My Employees',
        icon: 'M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z',
        activePrefixes: ['/employee', '/manager/status', '/manager/doj']
      },
      {
        href: '/attendance',
        label: 'Attendance',
        icon: 'M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z',
        activePrefixes: ['/attendance', '/manager/attendance', '/manager/today_attendance']
      },
      {
        href: '/leave',
        label: 'Leaves',
        icon: 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z',
        activePrefixes: ['/leave', '/manager/leave']
      },
      {
        href: '/manager/incentive',
        label: 'Incentive',
        icon: 'M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1',
        activePrefixes: ['/manager/incentive']
      },
      {
        href: '/manager/algo',
        label: 'Algo',
        icon: 'M9 17v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2m32-2v-2a4 4 0 00-4-4h-0.5a4 4 0 00-4 4v2m-16-6a4 4 0 100-8 4 4 0 000 8zm16 0a4 4 0 100-8 4 4 0 000 8z',
        activePrefixes: ['/manager/algo']
      },
      {
        href: '/manage_requests',
        label: 'Requests',
        icon: 'M7 8h10M7 12h4m1 8l-4-4H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-3l-4 4z',
        activePrefixes: ['/manage_requests']
      }
    ],
    user: [
      {
        href: '/dashboard',
        label: 'Dashboard',
        icon: 'M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6',
        activePrefixes: ['/dashboard']
      },
      {
        href: '/employee',
        label: 'My Profile',
        icon: 'M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z',
        activePrefixes: ['/employee']
      },
      {
        href: '/uattendance',
        label: 'My Attendance',
        icon: 'M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z',
        activePrefixes: ['/uattendance']
      },
      {
        href: '/uleave',
        label: 'Leave Request',
        icon: 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z',
        activePrefixes: ['/uleave']
      },
      {
        href: '/urequest',
        label: 'My Requests',
        icon: 'M7 8h10M7 12h4m1 8l-4-4H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-3l-4 4z',
        activePrefixes: ['/urequest']
      },
      {
        href: '/uinsight',
        label: 'My Insights',
        icon: 'M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z',
        activePrefixes: ['/uinsight']
      }
    ]
  };

  let targetItems = configs[role] || [];

  if (role === 'admin' && (currentPath.startsWith('/incentive') || currentPath.startsWith('/algo'))) {
    targetItems = [
      ...targetItems.slice(0, 5),
      {
        href: '/algo',
        label: 'Algo',
        icon: 'M9 17v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2m32-2v-2a4 4 0 00-4-4h-0.5a4 4 0 00-4 4v2m-16-6a4 4 0 100-8 4 4 0 000 8zm16 0a4 4 0 100-8 4 4 0 000 8z',
        activePrefixes: ['/algo']
      },
      ...targetItems.slice(5)
    ];
  }

  const allowedPaths = new Set(targetItems.map(item => item.href.toLowerCase()));
  const existingLinks = new Map(
    Array.from(nav.querySelectorAll('.nav-link')).map(link => [normalizeSidebarPath(link.getAttribute('href')), link])
  );
  const divider = nav.querySelector('hr');
  const logoutLink = Array.from(nav.querySelectorAll('.nav-link')).find(
    link => normalizeSidebarPath(link.getAttribute('href')) === '/logout'
  );

  Array.from(nav.querySelectorAll('.nav-link')).forEach(link => {
    const linkPath = normalizeSidebarPath(link.getAttribute('href'));
    const isLogout = linkPath === '/logout';
    if (!isLogout && allowedPaths.size && !allowedPaths.has(linkPath)) {
      link.remove();
    }
  });

  targetItems.forEach(item => {
    const existingLink = existingLinks.get(item.href.toLowerCase());
    const link = existingLink
      ? syncSidebarLink(existingLink, item, currentPath)
      : buildSidebarLink(item, currentPath);
    nav.insertBefore(link, divider || logoutLink || null);
  });
}

function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.style.display = 'flex';
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.style.display = 'none';
}

function showAlert(message, type = 'success') {
  const alert = document.getElementById('alert');
  if (alert) {
    alert.textContent = message;
    alert.className = `toast ${type}`;
    alert.style.display = 'block';
    alert.style.borderLeftColor = (type === 'success') ? 'var(--success)' : 'var(--danger)';
    setTimeout(() => { alert.style.display = 'none'; }, 3000);
  } else {
    // fallback to native alert
    console.log(type, message);
  }
}

function initSharedDragScroll(root = document) {
  const containers = root.querySelectorAll('.table-drag-wrapper, .table-container');
  containers.forEach((container) => {
    if (container.dataset.dragScrollBound === 'true') return;
    if (!container.querySelector('table')) return;

    container.dataset.dragScrollBound = 'true';

    const setEnabledState = () => {
      const needsDrag = container.scrollWidth > container.clientWidth + 4;
      container.classList.toggle('drag-scroll-enabled', needsDrag);
      if (!needsDrag) {
        container.classList.remove('drag-scroll-active');
      }
      return needsDrag;
    };

    let isDown = false;
    let startX = 0;
    let scrollLeft = 0;

    const canStartFromTarget = (target) => {
      return !target.closest('button, input, select, a, textarea, label, [contenteditable="true"], .js-open-update');
    };

    const startAction = (event) => {
      if (!setEnabledState()) return;
      if (!canStartFromTarget(event.target)) return;

      isDown = true;
      container.classList.add('drag-scroll-active');
      const pageX = event.pageX || event.touches?.[0]?.pageX || 0;
      startX = pageX - container.offsetLeft;
      scrollLeft = container.scrollLeft;
    };

    const endAction = () => {
      isDown = false;
      container.classList.remove('drag-scroll-active');
    };

    const moveAction = (event) => {
      if (!isDown) return;

      const pageX = event.pageX || event.touches?.[0]?.pageX || 0;
      const x = pageX - container.offsetLeft;
      const walk = (x - startX) * 1.5;
      container.scrollLeft = scrollLeft - walk;

      if (event.touches) {
        event.preventDefault();
      }
    };

    setEnabledState();
    window.addEventListener('resize', setEnabledState);
    window.addEventListener('mouseup', endAction);
    container.addEventListener('mousedown', startAction);
    container.addEventListener('mouseleave', endAction);
    container.addEventListener('mouseup', endAction);
    container.addEventListener('mousemove', moveAction);
    container.addEventListener('touchstart', startAction, { passive: true });
    container.addEventListener('touchend', endAction);
    container.addEventListener('touchcancel', endAction);
    container.addEventListener('touchmove', moveAction, { passive: false });
  });
}

window.initSharedDragScroll = initSharedDragScroll;

function getStickyColumnCount(table) {
  const headerRow = table.querySelector('thead tr');
  if (!headerRow) return 0;

  const headers = Array.from(headerRow.children).map((cell) => ({
    text: (cell.textContent || '').trim().toLowerCase(),
    hasCheckbox: !!cell.querySelector('input[type="checkbox"]')
  }));

  const isCodeHeader = (value) => value === 'code' || value.includes('employee code');
  const isNameHeader = (value) => value.includes('employee name') || value.includes('name / tile');
  const isEmployeeHeader = (value) => value === 'employee' || value.includes('employee ');

  if (!headers.length) return 0;

  if ((headers[0].hasCheckbox || headers[0].text === '') && headers[1] && headers[2]) {
    if (isCodeHeader(headers[1].text) && isNameHeader(headers[2].text)) return 3;
    if (isEmployeeHeader(headers[1].text)) return 2;
  }

  if (headers[0] && headers[1]) {
    if (isCodeHeader(headers[0].text) && isNameHeader(headers[1].text)) return 2;
    if (isEmployeeHeader(headers[0].text)) return 1;
  }

  return 0;
}

function applyStickyColumnLayout(table) {
  const count = parseInt(table.dataset.stickyCols || '', 10) || getStickyColumnCount(table);
  if (!count) {
    table.removeAttribute('data-sticky-cols');
    return;
  }

  table.dataset.stickyCols = String(count);

  const headerRow = table.querySelector('thead tr');
  if (!headerRow) return;

  const cells = Array.from(headerRow.children);
  const widths = cells.slice(0, count).map((cell) => Math.ceil(cell.getBoundingClientRect().width));

  let offset = 0;
  widths.forEach((width, index) => {
    offset += index === 0 ? 0 : widths[index - 1];
    table.style.setProperty(`--sticky-left-${index + 1}`, `${offset}px`);
    table.style.setProperty(`--sticky-width-${index + 1}`, `${width}px`);
  });

  const wrapper = table.closest('.table-drag-wrapper, .table-container');
  if (wrapper) {
    wrapper.classList.toggle('has-frozen-columns', count > 0);
  }
}

function initStickyEmployeeTables(root = document) {
  const tables = root.querySelectorAll('.employee-table');
  tables.forEach((table) => {
    applyStickyColumnLayout(table);

    if (table.dataset.stickyObserverBound === 'true') return;
    table.dataset.stickyObserverBound = 'true';

    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(() => applyStickyColumnLayout(table));
      observer.observe(table);
      const wrapper = table.closest('.table-drag-wrapper, .table-container');
      if (wrapper) observer.observe(wrapper);
    } else {
      window.addEventListener('resize', () => applyStickyColumnLayout(table));
    }
  });
}

window.initStickyEmployeeTables = initStickyEmployeeTables;

function initNumberInputWheelGuard() {
  if (document.body?.dataset.numberWheelGuardBound === 'true') return;
  if (document.body) document.body.dataset.numberWheelGuardBound = 'true';

  document.addEventListener('wheel', (event) => {
    const target = event.target;
    if (target instanceof HTMLInputElement && target.type === 'number' && document.activeElement === target) {
      event.preventDefault();
    }
  }, { passive: false });
}

window.initNumberInputWheelGuard = initNumberInputWheelGuard;

function parseToneNumber(value) {
  const cleaned = String(value ?? '')
    .replace(/,/g, '')
    .replace(/rs\.?/gi, '')
    .replace(/[^\d.+-]/g, '')
    .trim();
  if (!cleaned || cleaned === '-' || cleaned === '+') return 0;
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : 0;
}

function applyIncentiveValueTones(root = document) {
  root.querySelectorAll('.js-value-tone').forEach((el) => {
    const kind = el.dataset.toneKind || 'amount';
    const rawValue = el.dataset.toneValue || el.textContent;
    const value = parseToneNumber(rawValue);
    el.classList.remove('positive', 'negative', 'zero', 'alert');

    if (value === 0) {
      el.classList.add('zero');
    } else if (kind === 'deduction') {
      el.classList.add(value > 0 ? 'negative' : 'positive');
    } else if (kind === 'alert') {
      el.classList.add(value > 0 ? 'alert' : 'negative');
    } else {
      el.classList.add(value > 0 ? 'positive' : 'negative');
    }
  });
}

window.applyIncentiveValueTones = applyIncentiveValueTones;

// Auto-hide any existing toasts after load
window.addEventListener('load', () => {
  stabilizeSidebar();
  initStickyEmployeeTables();
  initSharedDragScroll();
  initNumberInputWheelGuard();
  applyIncentiveValueTones();
  setTimeout(() => {
    document.querySelectorAll('.toast').forEach(t => t.style.display = 'none');
  }, 3000);
});

document.addEventListener('DOMContentLoaded', () => {
  initStickyEmployeeTables();
  initSharedDragScroll();
  initNumberInputWheelGuard();
  applyIncentiveValueTones();
});

// Close modals on ESC
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    document.querySelectorAll('.modal-overlay').forEach(m => m.style.display = 'none');
  }
});
