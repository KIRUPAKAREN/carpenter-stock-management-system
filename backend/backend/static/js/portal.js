async function loadPortal() {
  await ensureCsrf();
  const data = await api('/api/v1/commerce/portal/');
  document.getElementById('quotation-count').textContent = data.quotations.length;
  document.getElementById('invoice-count').textContent = data.invoices.length;
  document.getElementById('purchase-count').textContent = data.sales.length;
  document.getElementById('return-count').textContent = data.returns.length;
  document.getElementById('quotations').innerHTML = data.quotations.map(q => `<tr><td>${q.quotation_number}</td><td>${q.status}</td><td>${q.total_amount}</td></tr>`).join('') || '<tr><td colspan="3">No quotations</td></tr>';
  document.getElementById('invoices').innerHTML = data.invoices.map(i => `<tr><td>${i.invoice_number}</td><td>${i.sale_number}</td><td>${i.total_amount}</td><td><a href="/api/v1/commerce/invoices/${i.id}/pdf/">Download PDF</a></td></tr>`).join('') || '<tr><td colspan="4">No invoices</td></tr>';
}

document.getElementById('return-form').addEventListener('submit', async event => {
  event.preventDefault();
  await ensureCsrf();
  const response = await api('/api/v1/commerce/portal/', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(Object.fromEntries(new FormData(event.currentTarget))) });
  if (response) {
    event.currentTarget.reset();
    loadPortal();
  }
});
loadPortal().catch(() => window.location.href = '/login/');
