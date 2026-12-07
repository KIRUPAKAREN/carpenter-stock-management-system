document.getElementById('login-form').addEventListener('submit', async (event) => {
  event.preventEvent?.();
  event.preventDefault();
  const form = event.currentTarget;
  const error = document.getElementById('auth-error');
  error.textContent = '';
  const data = Object.fromEntries(new FormData(form));
  await ensureCsrf();
  const response = await fetch('/api/v1/auth/login/', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') || ''},
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) {
    error.textContent = result.detail || result.non_field_errors?.join(' ') || 'Sign in failed.';
    return;
  }
  window.location.href = result.user.role === 'customer' ? '/portal/' : '/dashboard/';
});
