document.getElementById('customer-register-form').addEventListener('submit', async event => {
  event.preventDefault();
  const error = document.getElementById('auth-error');
  error.textContent = '';
  await ensureCsrf();
  const response = await fetch('/api/v1/auth/register/customer/', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') || ''},
    body: JSON.stringify(Object.fromEntries(new FormData(event.currentTarget))),
  });
  const result = await response.json();
  if (!response.ok) {
    error.textContent = JSON.stringify(result).replace(/[{}["]+/g, ' ').trim();
    return;
  }
  window.location.href = '/login/';
});
