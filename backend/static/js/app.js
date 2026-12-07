async function ensureCsrf() {
  await fetch('/api/v1/auth/csrf/', {credentials: 'same-origin'});
}

function getCookie(name) {
  const pair = document.cookie.split('; ').find((row) => row.startsWith(`${name}=`));
  return pair ? decodeURIComponent(pair.split('=').slice(1).join('=')) : '';
}

async function api(path, options = {}) {
  options.credentials = 'same-origin';
  options.headers = {...(options.headers || {}), 'X-CSRFToken': getCookie('csrftoken') || ''};
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(await response.text());
  return response.status === 204 ? null : response.json();
}
