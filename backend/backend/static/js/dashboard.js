const endpoints = {
  inventory: '/api/v1/inventory/products/', customers: '/api/v1/customers/', vendors: '/api/v1/commerce/vendors/',
  quotations: '/api/v1/commerce/quotations/', sales: '/api/v1/commerce/sales/', purchases: '/api/v1/commerce/purchases/', employees: '/api/v1/employees/'
};

async function loadList(path) {
  await ensureCsrf();
  const data = await api(path);
  return data.results || data;
}

function escapeHtml(value) {
  return String(value ?? '-').replace(/[&<>'"]/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[character]));
}

function rows(items, fields, options = {}) {
  const headers = fields.map(([label]) => `<th>${escapeHtml(label)}</th>`).join('') + (options.actions ? '<th>Actions</th>' : '');
  document.getElementById('table-head').innerHTML = `<tr>${headers}</tr>`;
  document.getElementById('table-body').innerHTML = items.map(item => {
    const cells = fields.map(([, key]) => `<td>${escapeHtml(item[key])}</td>`).join('');
    const actions = options.actions ? `<td>${options.actions(item)}</td>` : '';
    return `<tr>${cells}${actions}</tr>`;
  }).join('') || '<tr><td colspan="10">No records</td></tr>';
}

async function postJson(path, payload) {
  await ensureCsrf();
  const response = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type':'application/json','X-CSRFToken':getCookie('csrftoken') || ''},
    body: JSON.stringify(payload),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(JSON.stringify(result));
  return result;
}

async function deleteRecord(path, id) {
  if (!confirm('Delete this record?')) return;
  await ensureCsrf();
  await api(`${path}${id}/`, {method:'DELETE'});
}

async function optionItems(path) {
  const items = await loadList(path);
  return items;
}

function selectOptions(items, valueKey, labelKey) {
  return items.map(item => `<option value="${escapeHtml(item[valueKey])}">${escapeHtml(item[labelKey])}</option>`).join('');
}

async function showView(view) {
  document.querySelectorAll('.nav button').forEach(button => button.classList.toggle('active', button.dataset.view === view));
  document.getElementById('page-title').textContent = view[0].toUpperCase() + view.slice(1);
  document.getElementById('panel-title').textContent = view === 'overview' ? 'Recent records' : view[0].toUpperCase() + view.slice(1);
  document.getElementById('module-form').innerHTML = '';

  const configurations = {
    inventory: [['SKU','sku'],['Name','name'],['Selling price','selling_price'],['Unit','unit']],
    customers: [['Name','name'],['Phone','phone'],['Email','email'],['Status','is_active']],
    vendors: [['Name','name'],['Phone','phone'],['Email','email'],['GST','gst_number']],
    quotations: [['Number','quotation_number'],['Customer','customer'],['Status','status'],['Total','total_amount']],
    sales: [['Number','sale_number'],['Customer','customer'],['Status','status'],['Total','total_amount']],
    purchases: [['Number','purchase_number'],['Vendor','vendor'],['Status','status'],['Total','total_amount']],
    employees: [['Code','employee_code'],['Name','full_name'],['Designation','designation'],['Phone','phone']],
  };

  if (view === 'overview') {
    const [customers, products, low, sales, shop] = await Promise.all([
      loadList('/api/v1/customers/'), loadList('/api/v1/inventory/products/'),
      loadList('/api/v1/inventory/stock/?low_stock=true'), loadList('/api/v1/commerce/sales/'),
      api('/api/v1/shops/my-shop/')
    ]);
    document.getElementById('customer-count').textContent = customers.length;
    document.getElementById('product-count').textContent = products.length;
    document.getElementById('low-stock-count').textContent = low.length;
    document.getElementById('sale-count').textContent = sales.length;
    document.getElementById('shop-name').textContent = shop.name;
    rows(sales.slice(0, 8), [['Sale','sale_number'],['Customer','customer'],['Status','status'],['Total','total_amount']]);
    return;
  }

  const items = await loadList(endpoints[view]);
  let actions;
  if (view === 'sales') {
    const invoices = await loadList('/api/v1/commerce/invoices/');
    actions = item => {
      const invoice = invoices.find(record => record.sale === item.id);
      const invoiceLink = invoice ? `<a href="/api/v1/commerce/invoices/${invoice.id}/pdf/" target="_blank">PDF</a> ` : '';
      const shareLinks = invoice ? `<button class="text-button notify-record" data-invoice="${invoice.id}" data-channel="whatsapp">WhatsApp</button> <button class="text-button notify-record" data-invoice="${invoice.id}" data-channel="sms">SMS</button> ` : '';
      return `${invoiceLink}${shareLinks}<button class="text-button delete-record" data-path="${endpoints[view]}" data-id="${item.id}">Delete</button>`;
    };
  } else {
    actions = item => `<button class="text-button delete-record" data-path="${endpoints[view]}" data-id="${item.id}">Delete</button>`;
  }
  rows(items, configurations[view], {actions});

  if (view === 'customers') {
    document.getElementById('module-form').innerHTML = `<form id="quick-customer" class="quick-form"><input name="name" placeholder="Customer name" required><input name="phone" placeholder="Mobile number" required><input name="email" placeholder="Email"><button class="primary">Add customer</button></form>`;
  }

  if (view === 'vendors') {
    document.getElementById('module-form').innerHTML = `<form id="quick-vendor" class="quick-form"><input name="name" placeholder="Vendor name" required><input name="phone" placeholder="Phone"><input name="email" placeholder="Email"><input name="gst_number" placeholder="GST number"><button class="primary">Add vendor</button></form>`;
  }

  if (view === 'inventory') {
    const categories = await optionItems('/api/v1/inventory/categories/');
    document.getElementById('module-form').innerHTML = `<form id="quick-product" class="quick-form"><select name="category" required>${selectOptions(categories,'id','name')}</select><input name="sku" placeholder="SKU" required><input name="name" placeholder="Product name" required><input name="cost_price" type="number" step="0.01" placeholder="Cost"><input name="selling_price" type="number" step="0.01" placeholder="Selling price"><select name="unit"><option value="pcs">Pieces</option><option value="cft">Cubic feet</option><option value="sqft">Square feet</option><option value="sheet">Sheets</option><option value="meter">Meters</option></select><button class="primary">Add product</button></form>`;
  }

  if (view === 'employees') {
    document.getElementById('module-form').innerHTML = `<form id="quick-employee" class="quick-form"><input name="employee_code" placeholder="Employee code" required><input name="full_name" placeholder="Full name" required><input name="phone" placeholder="Phone" required><input name="joining_date" type="date" required><select name="designation"><option value="carpenter">Carpenter</option><option value="manager">Manager</option><option value="accountant">Accountant</option><option value="sales">Sales</option></select><button class="primary">Add employee</button></form>`;
  }

  if (view === 'sales' || view === 'quotations' || view === 'purchases') {
    const [customers, vendors, products] = await Promise.all([
      optionItems('/api/v1/customers/'), optionItems('/api/v1/commerce/vendors/'), optionItems('/api/v1/inventory/products/')
    ]);
    if (view === 'purchases') {
      document.getElementById('module-form').innerHTML = `<form id="quick-purchase" class="quick-form"><select name="vendor" required>${selectOptions(vendors,'id','name')}</select><input name="purchase_number" placeholder="Purchase number" required><input name="purchase_date" type="date" required><select name="product" required>${selectOptions(products,'id','name')}</select><input name="quantity" type="number" step="0.01" placeholder="Quantity" required><input name="unit_cost" type="number" step="0.01" placeholder="Unit cost" required><button class="primary">Record purchase</button></form>`;
    } else {
      const prefix = view === 'sales' ? 'Sale' : 'Quotation';
      document.getElementById('module-form').innerHTML = `<form id="quick-${view}" class="quick-form"><select name="customer" required>${selectOptions(customers,'id','name')}</select><input name="number" placeholder="${prefix} number" required><input name="date" type="date" required><select name="product" required>${selectOptions(products,'id','name')}</select><input name="quantity" type="number" step="0.01" placeholder="Quantity" required><input name="unit_price" type="number" step="0.01" placeholder="Unit price" required><button class="primary">Create ${prefix.toLowerCase()}</button></form>`;
    }
  }
}

async function start() {
  const shop = await api('/api/v1/shops/my-shop/');
  document.getElementById('shop-name').textContent = shop.name;
  await showView('overview');
  document.querySelectorAll('.nav button').forEach(button => button.addEventListener('click', () => showView(button.dataset.view)));
}

const menuButton = document.getElementById('menu-button');
if (menuButton) {
  menuButton.addEventListener('click', () => {
    if (window.bootstrap && document.getElementById('mobileSidebar')) {
      const offcanvas = bootstrap.Offcanvas.getOrCreateInstance(document.getElementById('mobileSidebar'));
      offcanvas.toggle();
    }
  });
}
start().catch(() => window.location.href = '/login/');

document.addEventListener('click', async event => {
  const notifyButton = event.target.closest('.notify-record');
  if (notifyButton) {
    const invoiceId = notifyButton.dataset.invoice;
    const channel = notifyButton.dataset.channel;
    try {
      if (channel === 'whatsapp') {
        const result = await api(`/api/v1/commerce/invoices/${invoiceId}/whatsapp/`);
        window.open(result.url, '_blank', 'noopener,noreferrer');
      } else {
        const result = await postJson(`/api/v1/commerce/invoices/${invoiceId}/send/`, {channel:'sms'});
        alert(result.status === 'sent' ? 'SMS sent.' : `SMS not sent: ${result.provider_response}`);
      }
    } catch (error) {
      alert(error.message);
    }
    return;
  }

  const button = event.target.closest('.delete-record');
  if (!button) return;
  try {
    await deleteRecord(button.dataset.path, button.dataset.id);
    window.location.reload();
  } catch (error) {
    alert(error.message);
  }
});

document.addEventListener('submit', async event => {
  const form = event.target;
  if (!['quick-customer','quick-vendor','quick-product','quick-employee','quick-sales','quick-quotations','quick-purchase'].includes(form.id)) return;
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  try {
    if (form.id === 'quick-customer') await postJson('/api/v1/customers/', data);
    if (form.id === 'quick-vendor') await postJson('/api/v1/commerce/vendors/', data);
    if (form.id === 'quick-product') {
      data.category = Number(data.category);
      data.cost_price = data.cost_price || '0';
      data.selling_price = data.selling_price || '0';
      await postJson('/api/v1/inventory/products/', data);
    }
    if (form.id === 'quick-employee') {
      data.daily_wage = '0'; data.monthly_salary = '0';
      await postJson('/api/v1/employees/', data);
    }
    if (form.id === 'quick-purchase') {
      await postJson('/api/v1/commerce/purchases/', {vendor:Number(data.vendor), purchase_number:data.purchase_number, purchase_date:data.purchase_date, items:[{product:Number(data.product),quantity:data.quantity,unit_cost:data.unit_cost}]});
    }
    if (form.id === 'quick-sales') {
      await postJson('/api/v1/commerce/sales/', {customer:Number(data.customer), sale_number:data.number, sale_date:data.date, status:'unpaid', items:[{product:Number(data.product),quantity:data.quantity,unit_price:data.unit_price,discount_percentage:'0'}]});
    }
    if (form.id === 'quick-quotations') {
      await postJson('/api/v1/commerce/quotations/', {customer:Number(data.customer), quotation_number:data.number, quotation_date:data.date, status:'draft', items:[{product:Number(data.product),quantity:data.quantity,unit_price:data.unit_price,discount_percentage:'0'}]});
    }
    const refreshView = {
      'quick-customer': 'customers',
      'quick-vendor': 'vendors',
      'quick-product': 'inventory',
      'quick-employee': 'employees',
      'quick-purchase': 'purchases',
      'quick-sales': 'sales',
      'quick-quotations': 'quotations',
    }[form.id];
    await showView(refreshView);
  } catch (error) {
    alert(error.message);
  }
});
