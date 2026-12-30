import Keycloak from '/keycloak.js';

const keycloak = new Keycloak({
  url: 'http://localhost:8180',
  realm: 'acme-games',
  clientId: 'acme-portal',
});
const employee = document.getElementById('employee');
const login = document.getElementById('login');
const logout = document.getElementById('logout');
const redirectUri = window.location.origin + '/';

login.addEventListener('click', () => {
  keycloak.login({ redirectUri }).catch(() => { employee.textContent = '로그인을 시작하지 못했습니다.'; });
});
logout.addEventListener('click', () => {
  keycloak.logout({ redirectUri }).catch(() => { employee.textContent = '로그아웃에 실패했습니다.'; });
});

try {
  const signedIn = await keycloak.init({ pkceMethod: 'S256', checkLoginIframe: false, redirectUri });
  const name = keycloak.idTokenParsed?.given_name ?? keycloak.idTokenParsed?.preferred_username;
  employee.textContent = signedIn ? `${name ?? '직원'} 님` : '로그아웃 상태';
  login.hidden = signedIn;
  logout.hidden = !signedIn;
} catch {
  employee.textContent = '회사 로그인에 연결하지 못했습니다.';
}
