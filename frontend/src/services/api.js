import axios from 'axios';

// Same-origin API in production; Vite proxies /api to Flask in development.
// Set VITE_API_URL to call an API on another origin.
const api = axios.create({
  baseURL: `${import.meta.env.VITE_API_URL || ''}/api/v1`
});

// Attach the auth token to every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// On an expired or invalid session, clear the token and go to the login page.
// Login and register return 401/4xx for bad input, so they are left alone.
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const url = error.config?.url || '';
    const isAuthCall = url.startsWith('/auth/login') || url.startsWith('/auth/register');
    if (error.response?.status === 401 && !isAuthCall) {
      localStorage.removeItem('token');
      if (window.location.pathname !== '/login') {
        window.location.assign('/login');
      }
    }
    return Promise.reject(error);
  }
);

export default api;
