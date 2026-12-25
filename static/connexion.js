'use strict';
const f = document.querySelector('form'), err = document.querySelector('#err'), bt = document.querySelector('.b'), mdp = document.querySelector('#mdp');
document.querySelector('#voir').addEventListener('click', e => {
  const clair = mdp.type === 'password';
  mdp.type = clair ? 'text' : 'password';
  e.currentTarget.setAttribute('aria-label', clair ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
  e.currentTarget.querySelector('use').setAttribute('href', clair ? '#i-oeil-non' : '#i-oeil');
});
f.addEventListener('submit', async e => {
  e.preventDefault();
  err.hidden = true; bt.disabled = true; bt.textContent = 'Connexion…';
  try {
    const r = await fetch('/api/connexion', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Planning-Watch': '1' },
      body: JSON.stringify({ utilisateur: f.utilisateur.value.trim(), motdepasse: mdp.value }),
    });
    if (r.ok) { location.href = '/'; return; }
    const d = await r.json().catch(() => ({}));
    err.querySelector('div').textContent = d.erreur || 'Connexion impossible pour le moment.';
  } catch { err.querySelector('div').textContent = 'Le serveur ne répond pas. Vérifie ta connexion internet.'; }
  err.hidden = false; bt.disabled = false; bt.textContent = 'Se connecter';
  mdp.select();
});
