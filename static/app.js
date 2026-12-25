/* planning-watch — interface du dashboard (sans dépendance) */
'use strict';
(() => {

/* ------------------------------------------------------------------ outils */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const ENT = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
class Html { constructor(s) { this.s = s; } }
const sur = x => x == null || x === false ? '' : Array.isArray(x) ? x.map(sur).join('')
  : x instanceof Html ? x.s : String(x).replace(/[&<>"']/g, c => ENT[c]);
/** Espaces insécables du français : jamais de « : » ou de « € » seul en début de ligne. */
const fr = s => s == null ? s : String(s).replace(/ ([:;?!»%€])/g, '\u00a0$1').replace(/« /g, '«\u00a0');
const cache = new WeakMap();
/** Gabarit HTML : tout ce qui est inséré est échappé, sauf un autre gabarit. */
const h = (p, ...v) => {
  let t = cache.get(p);
  if (!t) cache.set(p, t = p.map(fr));
  return new Html(t.reduce((a, s, i) => a + s + (i < v.length ? sur(v[i]) : ''), ''));
};
const ic = n => h`<svg class="i" aria-hidden="true"><use href="#i-${n}"/></svg>`;

const jour = iso => { const [a, m, j] = iso.slice(0, 10).split('-'); return new Date(+a, m - 1, +j, 12); };
const isoDe = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const plusJours = (iso, n) => { const d = jour(iso); d.setDate(d.getDate() + n); return isoDe(d); };
const F = o => new Intl.DateTimeFormat('fr-FR', o);
const fCourt = F({ weekday: 'short', day: 'numeric', month: 'short' }), fLong = F({ weekday: 'long', day: 'numeric', month: 'long' }),
  fMois = F({ month: 'long', year: 'numeric' }), fMoisC = F({ month: 'short' }), fJM = F({ day: 'numeric', month: 'short' }), fJS = F({ weekday: 'long' });
const jma = iso => F({ day: 'numeric', month: 'long', year: 'numeric' }).format(jour(iso));
const court = iso => fCourt.format(jour(iso)), long = iso => fLong.format(jour(iso)), jm = iso => fJM.format(jour(iso));
const mois = cle => fMois.format(jour(cle + '-01'));
const Maj = s => s.charAt(0).toUpperCase() + s.slice(1);
const nb = (x, n = 2) => new Intl.NumberFormat('fr-FR', { maximumFractionDigits: n }).format(x).replace(/\u202f/g, '\u00a0');
const eur = (x, n = 2) => new Intl.NumberFormat('fr-FR', { minimumFractionDigits: n, maximumFractionDigits: n }).format(x).replace(/\u202f/g, '\u00a0').replace('-', '−') + '\u00a0€';
const hm = x => { const m = Math.round(Math.abs(x) * 60), a = Math.floor(m / 60), b = m % 60; return a ? `${a}\u00a0h${b ? '\u00a0' + String(b).padStart(2, '0') : ''}` : `${b}\u00a0min`; };
const pl = (n, mot, plus) => `${nb(n)}\u00a0${n >= 2 ? plus || mot + 's' : mot}`;
const TRAVAIL = ['matin', 'aprem', 'fret', 'formation'];
const NOMS = { matin: 'Matin', aprem: 'Après-midi', fret: 'Fret', formation: 'Formation', cp: 'Congé', maladie: 'Maladie', absence: 'Absence', repos: 'Repos', autre: 'Autre', inconnu: 'Non publié' };
const PETITS = { cp: 'CP', absence: 'Abs.', maladie: 'Mal.', formation: 'Form.', inconnu: '?' };   // cases étroites du téléphone
const ICONES = { matin: 'matin', aprem: 'aprem', fret: 'fret', formation: 'formation', cp: 'cp', maladie: 'maladie', absence: 'absence', repos: 'repos', autre: 'info', inconnu: 'sablier' };

const memoire = {
  lire(k) { try { return localStorage.getItem('pw_' + k); } catch { return null; } },
  ecrire(k, v) { try { localStorage.setItem('pw_' + k, v); } catch { /* navigation privée */ } },
};

/* -------------------------------------------------------------------- état */
let E = null;                 // tout ce que renvoie le serveur
let page = 'planning', chargeLe = 0;
const ui = { mois: null, prev: 0, tousModifs: false, filtre: 'tout', cherche: '', modifs: {}, depuis: null, tousCtrl: false };
let bulles = [];

const PAGES = {
  planning: ['Planning', 'planning'], paie: ['Paie', 'paie'], notes: ['Notes', 'notes'],
  stats: ['Statistiques', 'stats', 'Stats'], synchro: ['Synchro', 'synchro'], reglages: ['Réglages', 'reglages'],
};

async function api(chemin, corps, options = {}) {
  const r = await fetch(chemin, corps === undefined ? { headers: { Accept: 'application/json' } } : {
    method: 'POST', headers: { 'Content-Type': options.type || 'application/json', 'X-Planning-Watch': '1' },
    body: options.type ? corps : JSON.stringify(corps),
  });
  if (r.status === 401) { location.href = '/connexion'; throw new Error('Reconnecte-toi.'); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erreur || 'Le serveur ne répond pas comme prévu.');
  return d;
}

async function charger(silencieux) {
  try {
    E = await api('/api/etat');
    chargeLe = Date.now();
    rendre();
  } catch (e) {
    if (!E) $('#page').innerHTML = sur(h`<div class="vide-page">${ic('alerte')}<h2>Impossible de charger tes données</h2>
      <p>${e.message}</p><p><button class="b" data-a="recharger">Réessayer</button></p></div>`);
    else if (!silencieux) toast(e.message, true);
  }
}

/* ------------------------------------------------------------------- rendu */
const bulle = contenu => { bulles.push(contenu); return bulles.length - 1; };
const info = texte => texte ? h`<button class="info" type="button" data-b="${bulle(h`${fr(texte)}`)}" aria-label="Explication">${ic('info')}</button>` : '';

function rendre() {
  if (!E) return;
  bulles = [];
  const [titre, icone] = PAGES[page];
  const [, notesNeuves] = nouvelles();
  document.title = `${titre}, planning-watch`;
  $('.haut [data-a=synchro]').hidden = page === 'synchro';
  $('#titre').innerHTML = sur(h`${ic(icone)}${titre}`);
  $('#page').innerHTML = sur(({ planning: vuePlanning, paie: vuePaie, notes: vueNotes, stats: vueStats, synchro: vueSynchro, reglages: vueReglages })[page]());
  $$('[data-page]').forEach(a => a.dataset.page === page ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $$('[data-puce=notes]').forEach(p => { p.hidden = !notesNeuves || page === 'notes'; p.textContent = notesNeuves; });
  $$('[data-puce=synchro]').forEach(p => { p.hidden = !E.synchro.version.disponible; });
  const s = E.synchro, etat = s.ok === false ? ['pb', 'Dernier passage en erreur'] : s.bloque ? ['att', 'Document à valider'] : s.dernier ? ['ok', 'Synchro ' + depuis(s.dernier)] : ['', 'Pas encore de passage'];
  $('#pied-etat').innerHTML = sur(h`<span class="point ${etat[0]}"></span>${etat[1]}`);
  $('#pied-version').textContent = `Version ${s.version.locale}`;
  poserSurligne();
  if (page === 'notes') { const plus = E.notes[0]?.quand; if (plus) memoire.ecrire('notes_vues', plus); }
}

const depuis = iso => {
  const m = Math.max(0, (Date.now() - new Date(iso)) / 60000);
  if (m < 1.5) return "à l'instant";
  if (m < 60) return `il y a ${Math.round(m)}\u00a0min`;
  if (m < 24 * 60) return `il y a ${Math.round(m / 60)}\u00a0h`;
  return `il y a ${pl(Math.round(m / 1440), 'jour')}`;
};
const heure = iso => `${+iso.slice(11, 13)}\u00a0h${iso.slice(14, 16) === '00' ? '' : '\u00a0' + iso.slice(14, 16)}`;
const quand = iso => { const j = iso.slice(0, 10), a = E.aujourdhui; return (j === a ? "aujourd'hui" : j === plusJours(a, -1) ? 'hier' : court(j)) + ' à ' + heure(iso); };

function nouvelles() {
  const vu = memoire.lire('notes_vues');
  if (!vu) return [[], 0];
  const n = E.notes.filter(x => x.quand && x.quand > vu);
  return [n, n.length];
}

/* ================================================================ PLANNING */
const parJour = () => new Map(E.planning.jours.map(j => [j.d, j]));
const travaille = j => j && TRAVAIL.includes(j.cat);

function prochainPoste() {
  const t = new Date();
  for (const j of E.planning.jours) {
    if (!travaille(j) || j.a == null) continue;
    const d = jour(j.d); d.setHours(0, 0, 0, 0);
    const deb = new Date(+d); deb.setMinutes(j.a);
    const fin = new Date(+d); fin.setMinutes(j.b);
    if (fin > t) return { j, deb, fin, encours: deb <= t };
  }
  return null;
}
const nomJour = iso => { const a = E.aujourdhui; return iso === a ? "Aujourd'hui" : iso === plusJours(a, 1) ? 'Demain' : Maj(jour(iso) - jour(a) < 6.5 * 864e5 ? fJS.format(jour(iso)) : long(iso)); };
const duree = ms => { const m = Math.round(ms / 60000); if (m < 60) return `${m}\u00a0min`; const hh = Math.floor(m / 60); return hh < 24 ? `${hh}\u00a0h${m % 60 && hh < 10 ? '\u00a0' + String(m % 60).padStart(2, '0') : ''}` : `${Math.floor(hh / 24)}\u00a0j ${hh % 24 ? hh % 24 + '\u00a0h' : ''}`.trim(); };
const NOM_CODE = { 'H+': 'Heures sup', DEC_48h: 'Changé à moins de 48 h', 'V+': 'Vacation ajoutée', RET_VOL: 'Retard de vol', PARIFS: 'PARIF', SOL: 'Solidarité', PM: 'Planning modifié', FOR: 'Formation', SCE_TEST: 'Test', SMS_AUTO_MODIF_PLAN: 'Modifié par SMS' };

function piste(j, ici) {
  const seg = j && j.a != null && (travaille(j) || j.cat === 'maladie');
  const g = seg ? j.a / 14.4 : 0, l = seg ? (Math.min(j.b, 1440) - j.a) / 14.4 : 0;
  const t = new Date();
  return h`<span class="piste" data-cat="${j ? j.cat : 'inconnu'}">${seg ? h`<i class="${j.src === 'v' ? 'prev' : ''}" style="left:${g.toFixed(2)}%;width:${l.toFixed(2)}%"></i>` : ''}${ici ? h`<span class="ici" style="left:${((t.getHours() * 60 + t.getMinutes()) / 14.4).toFixed(2)}%"></span>` : ''}</span>`;
}

function vuePlanning() {
  const J = parJour(), a = E.aujourdhui;
  if (!E.planning.jours.length) return h`<div class="carte vide-page">${ic('planning')}<h2>Pas encore de planning</h2>
    <p>Lance une première synchro : je vais chercher ton planning sur le site, ça prend moins d'une minute.</p>
    <p><button class="b p" data-a="synchro">${ic('synchro')}Synchroniser maintenant</button></p></div>`;
  return h`${vedette(J, a)}${tuilesPlanning(J, a)}
    <div class="grille g-large bloc">${calendrier(J, a)}${changements()}</div>`;
}

function vedette(J, a) {
  const p = prochainPoste();
  const sept = Array.from({ length: 7 }, (_, i) => plusJours(a, i));
  return h`<section class="vedette" data-tuto="poste"><div class="poste">${p ? h`
      <div class="quoi">${p.encours ? 'En poste' : 'Prochaine prise de poste'}</div>
      <div class="quand num">${p.encours ? h`<small>Fin à</small>${p.j.fin}` : h`<small>${nomJour(p.j.d)}</small>${p.j.deb}`}</div>
      <div class="suite">${p.encours ? `Encore ${duree(p.fin - new Date())}` : `Dans ${duree(p.deb - new Date())}, jusqu'à ${p.j.fin} (${hm(p.j.h)})`}</div>
      <div class="etiqs"><span class="etiq x">${ic(ICONES[p.j.cat])}${NOMS[p.j.cat]}</span>
        ${p.j.n ? h`<span class="etiq">${ic('lune')}${hm(p.j.n)} de nuit</span>` : ''}
        ${p.j.ferie ? h`<span class="etiq">${p.j.ferie}, férié</span>` : ''}
        ${(p.j.codes || []).filter(c => c !== 'PM' && c !== 'FOR').map(c => h`<span class="etiq">${NOM_CODE[c] || c}</span>`)}
        ${p.j.src === 'v' ? h`<span class="etiq a">Prédiction</span>` : ''}</div>`
    : h`<div class="quoi">Prochaine prise de poste</div><div class="quand">Rien de prévu</div><div class="suite">Aucun poste dans le planning connu.</div>`}</div>
    <div class="bandes">${sept.map(d => { const j = J.get(d); return h`<button class="bande ${d === a ? 'auj' : ''}" data-a="fiche" data-d="${d}">
        <span class="j">${court(d).replace(/ [^ ]+$/, '')}</span>${piste(j, d === a)}
        <span class="h num ${travaille(j) ? '' : 'vide'}">${travaille(j) ? `${j.deb} – ${j.fin}` : j ? NOMS[j.cat] : '?'}</span></button>`; })}
      <div class="axe24"><span></span><div><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>24 h</span></div><span></span></div>
    </div></section>`;
}

function tuilesPlanning(J, a) {
  const lundi = plusJours(a, -((jour(a).getDay() + 6) % 7));
  const sem = Array.from({ length: 7 }, (_, i) => J.get(plusJours(lundi, i))).filter(travaille);
  const heures = sem.reduce((s, j) => s + (j.h || 0), 0);
  let r = null, n = 0;
  for (let i = 0; i < 70; i++) {
    const d = plusJours(a, i), j = J.get(d);
    if (j && !travaille(j) && j.cat !== 'inconnu') { if (!r) r = d; n++; } else if (r) break;
  }
  let we = null;
  for (let i = 0; i < 90 && !we; i++) {
    const d = plusJours(a, i);
    if (jour(d).getDay() !== 6) continue;
    const s = J.get(d), m = J.get(plusJours(d, 1));
    if (s && m && !travaille(s) && !travaille(m)) we = [d, s.src === 'v' || m.src === 'v'];
  }
  const lim = plusJours(a, -30), mod = E.planning.modifs.filter(m => m.vu.slice(0, 10) >= lim), c48 = mod.filter(m => m.court).length;
  return h`<div class="tuiles bloc" data-tuto="tuiles">
    ${tuile('horloge', '', 'Cette semaine', heures ? hm(heures) : 'Repos', sem.length ? pl(sem.length, 'poste') : 'aucun poste')}
    ${tuile('repos', 'canard', 'Prochain repos', r ? r === a ? "Aujourd'hui" : Maj(court(r)) : 'Pas en vue', r ? n > 1 ? `${n} jours d'affilée` : '1 jour' : '')}
    ${tuile('weekend', 'bleu', 'Prochain week-end libre', we ? jm(we[0]) : 'Pas en vue', we ? we[1] ? 'selon la prédiction' : 'samedi et dimanche' : 'dans ce que je connais')}
    ${tuile('modif', 'ambre', 'Changements sur 30 jours', String(mod.length), c48 ? `dont ${c48} à moins de 48 h` : 'aucun à moins de 48 h')}
  </div>`;
}
const tuile = (i, c, nom, val, plus) => h`<div class="tuile"><div class="carre ${c}">${ic(i)}</div><div><div class="nom">${nom}</div><div class="val">${val}</div>${plus ? h`<div class="plus">${plus}</div>` : ''}</div></div>`;

const BADGE = { DEC_48h: '48h', 'H+': 'H+', 'V+': 'V+', RET_VOL: 'Vol', SOL: 'SOL', PM: 'PM' };
function calendrier(J, a) {
  const tous = [...new Set(E.planning.jours.map(j => j.d.slice(0, 7)))].sort();
  if (!tous.includes(ui.mois)) ui.mois = tous.includes(a.slice(0, 7)) ? a.slice(0, 7) : tous[0];
  const pub = E.planning.publie_jusque, M = ui.mois, prem = jour(M + '-01');
  const nbj = new Date(prem.getFullYear(), prem.getMonth() + 1, 0).getDate(), vide = (prem.getDay() + 6) % 7;
  const cases = Array.from({ length: vide }, () => h`<div class="case vide"></div>`);
  const limite = h`<div class="limite" data-tuto="limite">Prédiction à partir d'ici</div>`;
  if (pub && M + '-01' > pub) cases.unshift(limite);
  for (let n = 1; n <= nbj; n++) {
    const d = `${M}-${String(n).padStart(2, '0')}`;
    cases.push(caseJour(J.get(d), d, d === a));
    const finSem = (vide + n) % 7 === 0 || n === nbj;
    const debSem = plusJours(d, -((jour(d).getDay() + 6) % 7));
    if (finSem && pub && pub >= debSem && pub <= d && pub >= M + '-01') cases.push(limite);
  }
  const p = E.planning.prediction;
  return h`<section class="carte" data-tuto="calendrier"><header><h2>Mon calendrier</h2>
      <div class="mois-choix droite" role="group" aria-label="Mois affiché">${tous.map(m => h`<button data-a="mois" data-m="${m}" aria-pressed="${m === M}">${Maj(fMoisC.format(jour(m + '-01')))}</button>`)}</div></header>
    <div class="cal">${['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim'].map(j => h`<div class="js">${j}</div>`)}${cases}</div>
    <div class="legende">${['matin', 'aprem', 'fret', 'formation', 'cp', 'maladie'].map(c => h`<span data-cat="${c}"><i></i>${NOMS[c]}</span>`)}<span><i class="prev"></i>Prédiction</span></div>
    ${p.active ? h`<p class="aide bloc">Les jours en pointillés sont devinés avec la rotation de 8 semaines${p.ligne ? ` (tu es en ligne ${p.ligne} cette semaine)` : ''}${p.reussite ? `. Sur les 12 dernières semaines connues, ${p.reussite} % des jours travail ou repos étaient justes` : ''}.${E.planning.parution ? ` Le prochain planning devrait tomber vers le ${long(E.planning.parution)}.` : ''}</p>`
      : h`<p class="aide bloc">Pas encore assez de planning connu pour prédire la suite : il me faut environ 3 semaines.</p>`}</section>`;
}
function caseJour(j, d, auj) {
  const n = +d.slice(8), cl = ['case'];
  if (!j) return h`<div class="case inconnu ${auj ? 'auj' : ''}"><span class="n">${n}</span></div>`;
  const plein = j.cat !== 'repos' && j.cat !== 'inconnu';
  if (plein) cl.push('plein'); if (j.cat === 'repos') cl.push('repos'); if (j.src === 'v') cl.push('prev'); if (auj) cl.push('auj');
  const codes = Object.keys(BADGE).filter(c => (j.codes || []).includes(c)).slice(0, 2);
  const lib = { fret: 'Fret', formation: 'Formation' }[j.cat] || ((j.codes || []).includes('PARIFS') ? 'PARIF' : '');
  return h`<button class="${cl.join(' ')}" data-cat="${j.cat}" data-a="fiche" data-d="${d}" aria-label="${long(d)}, ${NOMS[j.cat]}${j.deb && plein ? ` de ${j.deb} à ${j.fin}` : ''}${j.src === 'v' ? ', prédiction' : ''}">
    <span class="n ${j.ferie ? 'f' : ''}">${n}${j.ferie && codes.length < 2 ? h`<span class="fer">${j.ferie}</span>` : ''}</span>
    ${codes.length ? h`<span class="cd">${codes.map(c => h`<b class="${c === 'H+' || c === 'DEC_48h' ? 'fort' : ''}">${BADGE[c]}</b>`)}</span>` : ''}
    ${j.deb ? h`<span class="t num"><span>${j.deb}</span><span>${j.fin}</span></span><span class="g">${lib || (j.cat === 'maladie' ? 'Maladie' : j.h ? hm(j.h) : '')}</span>` : h`<span class="g">${PETITS[j.cat] ? h`<span class="grand">${NOMS[j.cat]}</span><span class="petit-e">${PETITS[j.cat]}</span>` : NOMS[j.cat]}</span>`}</button>`;
}

const SANS_CODE = "Prévenu à moins de 48 h, mais le planning n'affiche pas le code DEC_48h. Sur les bulletins contrôlés, c'est ce code (ou V+, ou RET_VOL) qui déclenche la prime de décalage : ça vaut une question à la planification.";
function etiqsModif(m) {
  return h`${m.court ? h`<span class="etiq a">${ic('chrono')}${Math.floor(m.preavis)} h avant la prise de poste</span>${m.code48 ? h`<span class="etiq v">Code DEC_48h</span>` : h`<span class="etiq">Sans code DEC_48h</span>`}` : ''}
    ${m.retro ? h`<span class="etiq r">Modifié après coup</span>` : ''}
    ${m.delta ? h`<span class="etiq">${m.delta > 0 ? '+' : '−'}${hm(m.delta / 60)}</span>` : ''}
    ${m.retires.filter(c => NOM_CODE[c] && c !== 'PM').map(c => h`<span class="etiq r">Retiré : ${NOM_CODE[c]}</span>`)}`;
}
const ICO_MODIF = { retire: 'non', libere: 'repos', ajoute: 'modif', absence: 'absence', maladie: 'maladie', cp: 'cp', code: 'info', horaire: 'horloge' };
function changements() {
  const L = [...E.planning.modifs.map(m => ({ ...m, k: 'm' })), ...E.planning.publications.map(p => ({ ...p, k: 'p' }))].sort((x, y) => x.vu < y.vu ? 1 : -1);
  const vus = ui.tousModifs ? L : L.slice(0, 6);
  return h`<section class="carte" data-tuto="changements"><header><h2>Derniers changements</h2></header>
    ${L.length ? h`<div class="liste">${vus.map(m => m.k === 'p' ? h`<div class="item">${ic('annonce')}<div class="corps"><div class="tit">Nouveau planning publié</div><div class="sous">du ${jm(m.du)} au ${jm(m.au)}, vu ${quand(m.vu)}</div></div></div>`
      : h`<button class="item" data-a="fiche" data-d="${m.d}">${ic(ICO_MODIF[m.genre] || 'horloge')}<div class="corps"><div class="tit">${Maj(court(m.d))}</div>
        <div class="avant-apres num"><s>${m.avant}</s>${ic('fleche')}<b>${m.apres}</b></div>
        <div class="sous">vu ${quand(m.vu)}</div><div class="etiqs">${etiqsModif(m)}</div></div></button>`)}</div>
      ${L.length > 6 ? h`<button class="b petit bloc" data-a="tous-modifs">${ui.tousModifs ? 'Réduire la liste' : `Voir les ${L.length} derniers`}</button>` : ''}`
    : h`<p class="txt">Aucun changement enregistré. Dès qu'un horaire bouge, il apparaît ici avec l'heure où je l'ai vu.</p>`}</section>`;
}

function ouvrirFiche(d) {
  const j = parJour().get(d), modifs = E.planning.modifs.filter(m => m.d === d);
  const cat = j ? j.cat : 'inconnu', src = { r: 'Relevé officiel', b: 'Relevé provisoire', p: 'Planning publié', v: 'Prédiction' };
  const codes = (j && j.codes || []);
  $('#fiche').innerHTML = sur(h`<div class="fiche" data-cat="${cat}"><div class="tete"><div class="carre">${ic(ICONES[cat])}</div><div><h2>${Maj(long(d))}</h2><div class="txt">${NOMS[cat]}${j && j.ferie ? `, férié (${j.ferie})` : ''}</div></div>
      <button class="b nu rond ferme" data-a="fermer" aria-label="Fermer">${ic('croix')}</button></div>
    ${j && j.deb ? piste(j) : ''}
    <dl>${j && j.deb ? h`<dt>Horaire</dt><dd class="num">${j.blocs ? j.blocs.map(b => b.join(' – ')).join(', ') : `${j.deb} – ${j.fin}`}</dd>` : ''}
      ${j && j.h ? h`<dt>Durée</dt><dd>${hm(j.h)}</dd>` : ''}${j && j.n ? h`<dt>Heures de nuit</dt><dd>${hm(j.n)}</dd>` : ''}
      ${j ? h`<dt>Source</dt><dd>${src[j.src]}</dd>` : ''}${j && j.rel ? h`<dt>Sur le relevé ${info('Le relevé d\'activité suit le planning avec une ou deux semaines de retard. Je le reprends quand le mois est soldé, vers le 20 du mois suivant.')}</dt><dd>${j.rel}, pas encore à jour</dd>` : ''}</dl>
    ${codes.length ? h`<div class="bloc">${codes.map(c => h`<div class="item"><span class="etiq x">${c}</span><div class="corps sous" style="margin:3px 0 0">${fr(E.codes[c]) || 'Code inconnu, demande sa signification à la planification.'}</div></div>`)}</div>` : ''}
    ${modifs.length ? h`<h3 class="aide bloc">Historique de cette journée</h3><div class="liste bloc">${modifs.map(m => h`<div class="item"><div class="corps"><div class="avant-apres num"><s>${m.avant}</s>${ic('fleche')}<b>${m.apres}</b></div><div class="sous">vu ${quand(m.vu)}</div><div class="etiqs">${etiqsModif(m)}</div>${m.court && !m.code48 ? h`<p class="aide" style="margin-top:8px">${SANS_CODE}</p>` : ''}</div></div>`)}</div>` : ''}</div>`);
  $('#fiche').showModal();
}

/* ==================================================================== PAIE */
function vuePaie() {
  const P = E.paie, r = P.previsions[Math.min(ui.prev, P.previsions.length - 1)];
  return h`${P.previsions.length > 1 ? h`<div class="choix" role="group" aria-label="Bulletin">${P.previsions.map((x, i) => h`<button data-a="prev" data-i="${i}" aria-pressed="${x === r}">${Maj(mois(x.bulletin))}</button>`)}</div>` : ''}
    ${r ? prevision(r) : h`<div class="carte vide-page">${ic('paie')}<h2>Pas encore d'estimation</h2><p>Il me faut au moins un planning. Lance une synchro, le calcul se fait tout seul.</p></div>`}
    <div class="grille g-large bloc">${r ? detail(r) : h`<div></div>`}<div class="pile">${graphNets()}${ajoutBulletin()}${conges()}</div></div>
    ${controles()}`;
}
function prevision(r) {
  const c = r.compteurs, f = r.fiabilite, S = E.paie.suggestions;
  const diff = S && S.differences ? Object.keys(S.differences) : [];
  return h`<section class="net" data-tuto="net"><div><div class="lib">Net estimé, bulletin de ${mois(r.bulletin)}</div>
      <div class="gros">${nb(Math.round(r.net))}<small>\u00a0€</small></div>
      <div class="txt">avec tes heures de ${mois(r.mois)}, <span class="nw">brut ${eur(r.brut, 0)}</span></div></div>
      <div class="droite"><span class="etiq ${{ bon: 'v', moyen: 'a', faible: 'r' }[f.niveau]}">${ic({ bon: 'ok', moyen: 'sablier', faible: 'alerte' }[f.niveau])}${f.titre}</span><p>${fr(f.texte)}</p></div></section>
    ${r.sans_ppi ? h`<div class="avis bloc">${ic('pieces')}<div><b>La prime de performance est comptée dedans.</b> Elle est attendue sur ce bulletin, mais son montant n'est pas garanti. Sans elle, il resterait ${eur(r.sans_ppi, 0)} net.</div></div>` : ''}
    ${diff.length ? h`<div class="avis bloc">${ic('info')}<div><b>Ton bulletin de ${mois(S.mois)} n'a pas les mêmes barèmes que tes réglages.</b> ${diff.slice(0, 4).map(k => champ(k).libelle).join(', ')} : ${diff.length > 1 ? 'je peux les reprendre' : 'je peux le reprendre'} pour que l'estimation tombe juste.<br><button class="b petit" data-a="reprendre">Reprendre les valeurs du bulletin</button></div></div>`
      : !E.paie.configuree ? h`<div class="avis a bloc">${ic('alerte')}<div><b>Ce calcul utilise des barèmes par défaut.</b> Mets ton coefficient, ta mutuelle et ton transport, sinon le montant n'est pas le tien.<br><a class="b petit" href="#reglages">Régler mes barèmes</a></div></div>` : ''}
    ${r.alertes.map(a => h`<div class="avis a bloc">${ic('absence')}<div><b>Absence le ${long(a.d)}.</b> Je la compte comme non payée. Si elle est justifiée et payée, le net sera plus élevé.</div></div>`)}
    <div class="tuiles bloc" data-tuto="compteurs">
      ${tuile('horloge', '', 'Heures travaillées', hm(c.heures), c.cp ? `+ ${pl(c.cp, 'jour')} de congé` : `${c.connus + c.prevus} jours sur ${c.total}`)}
      ${tuile('lune', 'bleu', 'Heures de nuit', hm(c.nuit), `de ${E.reglages.valeurs.NUIT_DEBUT} h à ${E.reglages.valeurs.NUIT_FIN} h`)}
      ${tuile('agenda', 'canard', 'Le dimanche', c.dimanche ? hm(c.dimanche) : 'Aucune', c.ferie ? `+ ${hm(c.ferie)} de férié` : 'pas de férié travaillé')}
      ${tuile('panier', 'ambre', 'Paniers', String(c.paniers), 'un par jour travaillé')}</div>`;
}
const ligne = l => h`<tr><td>${l.nom}${info(l.aide)}${l.detail ? h`<span class="dt num">${l.detail}</span>` : ''}</td><td class="num">${eur(l.e)}</td></tr>`;
function detail(r) {
  return h`<section class="carte" data-tuto="detail"><header><h2>Le détail du calcul</h2></header><table class="compte"><tbody>
    ${r.lignes.map(ligne)}
    <tr class="tot"><td>Salaire brut</td><td class="num">${eur(r.brut)}</td></tr>
    ${r.cotisations.map(ligne)}
    <tr class="tit"><td colspan="2">Ajoutés après les cotisations</td></tr>
    ${r.ajouts.map(ligne)}
    ${r.impot ? h`<tr class="tot"><td>Net avant impôt</td><td class="num">${eur(r.avant_impot)}</td></tr>${ligne({ nom: 'Impôt à la source', detail: `${nb(E.reglages.valeurs.IMPOT)} % de ${eur(r.imposable)}`, e: -r.impot })}` : ''}
    <tr class="fin"><td>Net à payer</td><td class="num">${eur(r.net)}</td></tr></tbody></table>
    <p class="aide bloc">Non prévisibles, donc pas comptés : le remboursement de pressing et les primes exceptionnelles.</p></section>`;
}
function conges() {
  const c = E.paie.conges, L = [['legaux', 'Congés à prendre'], ['encours', 'En cours d\'acquisition'], ['suppl', 'Jours supplémentaires']].filter(([k]) => c && c[k]);
  if (!L.length) return '';
  return h`<section class="carte"><header><h2>Mes congés</h2></header><table class="compte"><tbody>${L.map(([k, n]) => h`<tr><td>${n}</td><td class="num">${pl(c[k].solde, 'jour')}</td></tr>`)}</tbody></table>
    <p class="aide bloc">D'après ton bulletin de ${mois(E.paie.dernier_bulletin)}. Les congés pris depuis ne sont pas encore déduits.</p></section>`;
}
function ajoutBulletin() {
  const B = E.synchro.bulletins;
  return h`<section class="carte" data-tuto="bulletin"><header><h2>Ajouter un bulletin</h2></header>
    ${E.serveur.chiffre ? h`<div class="depot" data-depot>${ic('envoyer')}<div>Dépose le PDF ici, ou</div><label class="b petit">Choisir un fichier<input type="file" accept="application/pdf" class="sr" data-bulletin></label></div>
      <p class="aide bloc">Seuls les montants sont gardés. Le PDF est effacé juste après la lecture.</p>`
    : h`<p class="txt">Mets tes PDF dans le dossier <b>bulletins</b> du serveur, avec FileZilla. Ils sont lus à la prochaine synchro, et comparés à tes heures.</p>
      <p class="aide bloc">L'envoi depuis cette page est coupé tant que le dashboard n'est pas en HTTPS : un bulletin contient ton numéro de sécu et ton adresse.</p>`}
    ${B.n ? h`<p class="aide bloc">${pl(B.n, 'bulletin')} ${B.n > 1 ? 'lus' : 'lu'}, le dernier est celui de ${mois(B.dernier)}.${B.manquants.length ? ` Il manque ${B.manquants.length > 1 ? 'ceux' : 'celui'} de ${B.manquants.map(mois).join(', ')}.` : ''}</p>` : ''}</section>`;
}
function graphNets() {
  const N = E.paie.nets, p = E.paie.previsions[0];
  if (N.length < 2) return '';
  const L = [...N.map(n => ({ ...n, reel: 1 })), ...(p ? [{ mois: p.bulletin, net: p.net, brut: p.brut, plus: p.lignes.filter(l => ['ppi', 'pasa', 'rappel'].includes(l.cle)) }] : [])].slice(-13);
  const max = Math.max(...L.map(n => n.net));
  return h`<section class="carte serre"><header><h2>Net versé par mois</h2></header><div class="colonnes">${L.map((n, i) => {
    const t = 88 * n.net / max;
    return h`<button type="button" class="${n.reel ? '' : 'creuse'}" data-b="${bulle(h`<b>${Maj(mois(n.mois))}</b>${n.reel ? '' : ' (estimé)'}<div class="l"><span>Net</span><b>${eur(n.net)}</b></div><div class="l"><span>Brut</span><span>${eur(n.brut)}</span></div>${n.plus.map(x => h`<div class="l"><span>${x.nom}</span><span>${eur(x.e)}</span></div>`)}`)}" aria-label="${mois(n.mois)} : ${eur(n.net)}">
      <i style="height:${t.toFixed(1)}%"></i>${i === L.length - 1 || n.net === max ? h`<b class="num" style="bottom:calc(${t.toFixed(1)}% + 4px)">${nb(Math.round(n.net))}</b>` : ''}</button>`; })}</div>
    <div class="colx">${L.map(n => h`<span>${fMoisC.format(jour(n.mois + '-01')).replace('.', '')}</span>`)}</div>
    <p class="aide bloc">En pointillés : l'estimation du prochain bulletin. Touche une barre pour le détail.</p></section>`;
}
const VERDICT = { ok: ['v', 'ok'], plus: ['bl', 'pieces'], moins: ['r', 'alerte'], inconnu: ['g', 'sablier'] };
function controles() {
  const C = E.paie.controles, b = E.paie.bilan;
  if (!C.length) return '';
  const vus = ui.tousCtrl ? C : C.slice(0, 6), u = (x, l) => `${nb(x)}${l.unite ? '\u00a0' + l.unite : ''}`;
  return h`<section class="carte bloc" data-tuto="controle"><header><h2>Contrôle de tes bulletins</h2>${info('Pour chaque mois, je compare les quantités payées avec ton relevé d\'activité officiel, ligne par ligne. Les régularisations arrivées plus tard sont prises en compte.')}</header>
    ${b.mois ? h`<div class="avis ${b.moins ? 'r' : 'v'}">${ic(b.moins ? 'alerte' : 'ok')}<div>${b.moins ? h`<b>${eur(-b.manque)} brut à réclamer</b> sur ${pl(b.moins, 'mois', 'mois')}. Ouvre la ligne en rouge pour voir quoi demander.` : h`<b>Rien à réclamer.</b>`} ${b.justes} mois sur ${b.mois} ${b.justes > 1 ? 'tombent' : 'tombe'} juste${b.plus ? h`, ${b.plus} ${b.plus > 1 ? 'sont' : 'est'} en ta faveur` : ''}.</div></div>` : ''}
    <div class="bloc">${vus.map(c => { const [cl, i] = VERDICT[c.etat];
      return h`<details class="ctrl"><summary><svg class="i ${cl}" aria-hidden="true"><use href="#i-${i}"/></svg><div class="corps"><div class="tit">${Maj(mois(c.mois))}</div><div class="sous aide">payé en ${mois(c.bulletin)}, net ${eur(c.net)}</div></div>
        <div class="bout" style="margin-left:auto;text-align:right">${{ ok: 'Conforme', plus: h`+${eur(c.surplus)}`, moins: h`<b class="r">${eur(c.manque)}</b>`, inconnu: h`<span class="aide">Heures inconnues</span>` }[c.etat]}</div>${ic('bas')}</summary>
        <div class="dedans"><table class="verif"><thead><tr><th>Ligne</th><th>Payé</th><th>Attendu</th><th>Écart</th></tr></thead><tbody>${c.lignes.map(l => h`<tr><td>${l.nom}</td><td class="num">${u(l.paye, l)}</td><td class="num">${l.etat === 'inconnu' ? '?' : u(l.attendu, l)}</td>
          <td class="num ${l.etat}">${{ ok: 'juste', plus: `+${eur(Math.abs(l.ecart_e))}`, moins: eur(-Math.abs(l.ecart_e)), inconnu: '' }[l.etat]}</td></tr>`)}</tbody></table>
          <p class="aide bloc">${c.etat === 'inconnu' ? `Il me manque des heures pour ce mois (${c.connus} jours connus sur ${c.total}) : le relevé d'activité n'est pas encore là.` : c.officiel ? 'Heures prises sur ton relevé officiel.' : 'Heures prises sur ton planning, le relevé officiel n\'est pas encore là.'}
          ${c.net_juste ? 'Du brut au net, le bulletin tombe juste.' : `Du brut au net, je trouve ${eur(c.net_recalcule)} : à vérifier.`}
          ${c.primes.length ? `Aussi versé : ${c.primes.map(p => `${p.nom.toLowerCase()} ${eur(p.e)}`).join(', ')}.` : ''}
          ${c.lignes.some(l => l.cle === 'decalage' && l.etat === 'moins') ? `Jours concernés par la prime de décalage : ${c.decalages.map(jm).join(', ').replace(/\.$/, '')}.` : ''}</p></div></details>`; })}</div>
    ${C.length > 6 ? h`<button class="b petit bloc" data-a="tous-ctrl">${ui.tousCtrl ? 'Réduire' : `Voir les ${C.length} mois`}</button>` : ''}</section>`;
}

/* =================================================================== NOTES */
const CATS = { paie: ['Paie', 'pieces', 'vert'], consignes: ['Consignes', 'annonce', 'bleu'], codes: ['Codes', 'cle', ''], planning: ['Planning', 'planning', 'ambre'], autre: ['Autres', 'notes', 'gris'] };
function vueNotes() {
  const N = E.notes;
  if (!N.length) return h`<div class="carte vide-page">${ic('notes')}<h2>Aucune note pour l'instant</h2><p>Dès qu'une note de service sort sur le site, elle arrive ici avec son PDF.</p></div>`;
  const cats = Object.keys(CATS).filter(c => N.some(n => n.cat === c));
  return h`<div class="recherche" data-tuto="notes"><label>${ic('loupe')}<span class="sr">Chercher une note</span><input type="search" placeholder="Chercher une note" value="${ui.cherche}" data-cherche></label>
      <button class="filtre" data-a="filtre" data-f="tout" aria-pressed="${ui.filtre === 'tout'}">Toutes</button>${cats.map(c => h`<button class="filtre" data-a="filtre" data-f="${c}" aria-pressed="${ui.filtre === c}">${CATS[c][0]}</button>`)}</div>
    <section class="carte"><div class="liste" id="liste-notes">${listeNotes()}</div></section>`;
}
const plat = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function listeNotes() {
  const L = E.notes.filter(n => (ui.filtre === 'tout' || n.cat === ui.filtre) && plat(n.titre).includes(plat(ui.cherche.trim())));
  const [, , ] = CATS.autre, vu = memoire.lire('notes_vues');
  if (!L.length) return h`<p class="txt">Aucune note ne correspond. Essaie un autre mot ou un autre filtre.</p>`;
  return h`${L.map(n => { const [nom, i, c] = CATS[n.cat], corps = h`<div class="carre ${c}">${ic(i)}</div><div class="corps"><div class="tit">${n.titre}</div><div class="sous">${nom}${n.quand ? `, reçue ${quand(n.quand)}` : ''}</div></div>`;
    return n.pdf ? h`<a class="item" href="/api/note/${n.pdf}" target="_blank" rel="noopener">${corps}<span class="etiq x bout">${ic('pdf')}Ouvrir</span></a>` : h`<div class="item">${corps}${vu && n.quand > vu ? h`<span class="etiq x bout">Nouvelle</span>` : ''}</div>`; })}`;
}

/* =================================================================== STATS */
function vueStats() {
  const S = E.stats, p = E.planning.prediction, M = S.modifs;
  if (S.jours < 7) return h`<div class="carte vide-page">${ic('stats')}<h2>Encore un peu tôt</h2><p>Les statistiques se remplissent toutes seules au fil des synchros. Reviens dans une ou deux semaines.</p></div>`;
  const jours = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'];
  const max = Math.max(1, ...S.presence.flat());
  const RAMPE = [[29, 27, 58], [74, 55, 168], [124, 92, 255], [205, 193, 255]];
  const coul = v => {
    if (!v) return 'var(--creux)';
    const x = Math.min(.9999, v / max) * 3, k = Math.floor(x), t = x - k;
    return `rgb(${RAMPE[k].map((c, i) => Math.round(c + (RAMPE[k + 1][i] - c) * t)).join(' ')})`;
  };
  const G = Object.entries(S.genres).filter(([k]) => k !== 'inconnu').sort((a, b) => b[1] - a[1]);
  return h`<div class="tuiles" data-tuto="stats">
      ${tuile('cycle', '', 'Prédiction juste', p.reussite ? `${p.reussite} %` : 'À venir', p.reussite ? 'jours travail ou repos, 12 semaines' : 'il faut plus de planning')}
      ${tuile('weekend', 'bleu', 'Week-ends travaillés', `${S.weekends.travailles} sur ${S.weekends.total}`, 'au moins un jour sur les deux')}
      ${tuile('modif', 'ambre', 'Changements suivis', String(M.n), M.depuis ? `depuis le ${jm(M.depuis)}` : '')}
      ${tuile('chrono', 'rouge', 'À moins de 48 h', String(M.preavis[1]), M.n ? `soit ${Math.round(100 * M.preavis[1] / M.n)} % des changements` : '')}</div>
    <section class="carte bloc"><header><h2>Quand tu travailles vraiment</h2>${info('Pour chaque case : la part des semaines où tu étais au poste à cette heure-là, sur les 12 derniers mois connus.')}</header>
      <div class="presence">${S.presence.map((l, i) => h`<span class="js">${jours[i].slice(0, 3)}</span>${l.map((v, k) => h`<button type="button" tabindex="${k % 6 ? -1 : 0}" style="background:${coul(v)}" data-b="${bulle(h`<b>${jours[i]}, ${k} h à ${k + 1} h</b><div class="l"><span>Au poste</span><b>${v} %</b></div>`)}" aria-label="${jours[i]} ${k} h : ${v} %"></button>`)}`)}
        <span></span>${[0, 6, 12, 18].map(k => h`<span class="hx">${k} h</span>`)}</div>
      <div class="echelle">jamais<i></i>${max} % du temps</div></section>
    <div class="grille g2 bloc">
      <section class="carte"><header><h2>Heures travaillées par mois</h2></header>${graphHeures(S.par_mois)}</section>
      <section class="carte"><header><h2>Tes journées sur 12 mois</h2></header><div class="barres" style="--lg:88px">${barres(G.map(([k, n]) => [NOMS[k], n, `var(--${TRAVAIL.concat('cp', 'maladie', 'absence').includes(k) ? k : 'trait2'})`]), n => pl(n, 'jour'))}</div></section>
      <section class="carte"><header><h2>Combien de temps à l'avance on te prévient</h2></header>${M.n ? h`<div class="barres" style="--lg:128px">${barres([['Après coup', M.preavis[0]], ['Moins de 48 h', M.preavis[1]], ['2 à 7 jours', M.preavis[2]], ['1 à 2 semaines', M.preavis[3]], ['Plus de 2 semaines', M.preavis[4]]])}</div>` : vide()}</section>
      <section class="carte"><header><h2>Les jours qui changent le plus</h2></header>${M.n ? h`<div class="barres" style="--lg:80px">${barres(jours.map((j, i) => [j, M.jours[i]]))}</div>` : vide()}</section>
      <section class="carte"><header><h2>Le jour où les changements tombent</h2></header>${M.n ? h`<div class="barres" style="--lg:80px">${barres(jours.map((j, i) => [j, M.tombes[i]]))}</div>` : vide()}</section>
      <section class="carte"><header><h2>Les nouveaux plannings</h2>${info("Un nouveau planning qui tombe n'est pas compté comme un changement : tous ses jours étaient simplement non publiés avant.")}</header>${E.planning.publications.length ? h`<table class="compte"><tbody>${E.planning.publications.map(p => h`<tr><td>${Maj(long(p.vu))}<span class="dt">du ${jm(p.du)} au ${jm(p.au)}</span></td><td>${pl(p.n, 'jour')}</td></tr>`)}</tbody></table>
        ${E.planning.parution ? h`<p class="txt bloc">Prochain attendu vers le <b>${long(E.planning.parution)}</b>.</p>` : ''}` : h`<p class="txt">Aucun nouveau planning vu pour l'instant.</p>`}</section></div>
    <section class="carte bloc"><header><h2>Les codes de ton planning</h2></header>${S.codes.length ? h`<table class="tab"><tbody>${S.codes.map(c => h`<tr><td><code>${c.code}</code></td><td>${fr(c.sens) || 'Signification inconnue'}<div class="aide">dernière fois le ${jm(c.dernier)}</div></td><td>${c.n}×</td></tr>`)}</tbody></table>` : h`<p class="txt">Aucun code rencontré pour l'instant.</p>`}</section>
    <p class="aide bloc">Calculé sur ${pl(S.jours, 'jour')} connus${S.depuis ? `, depuis le ${jma(S.depuis)}` : ''}. Les nouveaux plannings publiés ne comptent pas comme des changements.</p>`;
}
const vide = () => h`<p class="txt">Aucun changement enregistré pour l'instant.</p>`;
function barres(L, fmt = String) {
  const max = Math.max(1, ...L.map(l => l[1]));
  return L.map(([nom, n, c]) => h`<div class="barre"><span>${nom}</span><div><i style="width:calc((100% - 74px) * ${(n / max).toFixed(3)})${c ? `;--c:${c}` : ''}"></i><b class="num">${fmt(n)}</b></div></div>`);
}
function graphHeures(L) {
  if (!L.length) return h`<p class="txt">Il me faut au moins un mois complet.</p>`;
  const max = Math.max(1, ...L.map(m => m.h || 0)), der = L[L.length - 1];
  return h`<div class="cles"><span><i style="--c:var(--accent)"></i>Jour</span><span><i style="--c:#cfc3ff"></i>Nuit (21 h à 6 h)</span></div><div class="colonnes">${L.map(m => {
    if (m.h == null) return h`<button type="button" class="nc" data-b="${bulle(h`<b>${Maj(mois(m.mois))}</b><div>Heures inconnues</div>`)}" aria-label="${mois(m.mois)} : heures inconnues">?</button>`;
    const t = 88 * m.h / max, n = m.h ? 100 * m.n / m.h : 0;
    return h`<button type="button" data-b="${bulle(h`<b>${Maj(mois(m.mois))}</b>${m.encours ? ' (en cours)' : ''}<div class="l"><span>Travaillées</span><b>${hm(m.h)}</b></div><div class="l"><span>dont nuit</span><span>${hm(m.n)}</span></div><div class="l"><span>Jours</span><span>${m.j}</span></div>`)}" aria-label="${mois(m.mois)} : ${hm(m.h)}"><i style="height:${t.toFixed(1)}%;background:none;display:flex;flex-direction:column;gap:2px;border-radius:0"><span class="p2" style="height:${n.toFixed(1)}%;border-radius:4px 4px 0 0"></span><span style="flex:1;background:var(--accent)${n ? '' : ';border-radius:4px 4px 0 0'}"></span></i>${m.h === max || m === der ? h`<b class="num" style="bottom:calc(${t.toFixed(1)}% + 4px)">${nb(Math.round(m.h))}\u00a0h</b>` : ''}</button>`; })}</div>
    <div class="colx">${L.map(m => h`<span>${fMoisC.format(jour(m.mois + '-01')).replace('.', '')}</span>`)}</div>
    <p class="aide bloc">${der.encours ? `${Maj(mois(der.mois))} est en cours, compté jusqu'à aujourd'hui. ` : ''}Touche une barre pour le détail.</p>`;
}

/* ================================================================= SYNCHRO */
function prochainPassage() {
  const C = E.synchro.cron;
  if (!C.length) return null;
  const t = new Date(), m = t.getHours() * 60 + t.getMinutes(), s = C.find(x => x > m);
  const f = x => `${Math.floor(x / 60)}\u00a0h${x % 60 ? '\u00a0' + String(x % 60).padStart(2, '0') : ''}`;
  return s != null ? `aujourd'hui à ${f(s)}` : `demain à ${f(C[0])}`;
}
function vueSynchro() {
  const s = E.synchro, v = s.version, np = prochainPassage(), T = E.serveur.tache;
  const [cl, i, t, txt] = s.ok === false ? ['rouge', 'alerte', 'Le dernier passage a échoué', s.erreur || 'Le détail est dans le journal, plus bas.']
    : s.bloque ? ['ambre', 'notes', 'Un document bloque ton planning', `« ${s.bloque} » : valide-le sur le site du personnel, puis relance.`]
      : s.dernier ? ['vert', 'ok', 'Tout est à jour', `Dernier passage ${quand(s.dernier)}${s.duree ? `, en ${s.duree}\u00a0s` : ''}`] : ['gris', 'sablier', 'Aucun passage pour l\'instant', 'Lance le premier avec le bouton.'];
  const C = [['site', 'site', 'Site du personnel', 'Identifiants enregistrés', 'Remplis SITE_URL, SITE_LOGIN et SITE_PASSWORD dans le .env'], ['discord', 'discord', 'Discord', 'Relié à ton salon', 'Ajoute un webhook dans le .env'], ['email', 'email', 'Email', 'Adresse configurée', 'Remplis la partie email du .env'], ['agenda', 'agenda', 'Agenda', s.connexions.agenda.attente ? `${pl(s.connexions.agenda.attente, 'jour')} en attente` : 'Relié à Google Agenda', s.abonnement ? 'Par abonnement' : 'À relier dans les réglages']];
  return h`<section class="carte" data-tuto="synchro"><div class="statut"><div class="carre ${cl}">${ic(i)}</div><div><h2>${t}</h2><div class="txt">${txt}</div>
      <div class="aide">${np ? `Prochain passage automatique ${np}` : ''}</div></div><div class="actions"><button class="b p" data-a="synchro">${ic('synchro')}Synchroniser maintenant</button></div></div>
      ${np ? '' : h`<div class="avis a bloc">${ic('alerte')}<div><b>Aucun passage automatique n'est programmé.</b> Relance <b>bash installer.sh</b> sur le serveur : il ajoute les horaires tout seul.</div></div>`}
      <div id="suivi">${suivi(T)}</div></section>
    <div class="grille g2 bloc"><section class="carte" data-tuto="connexions"><header><h2>Connexions</h2></header><div class="liste">${C.map(([k, ico, nom, oui, non]) => { const c = s.connexions[k], actif = c.actif !== false;
      return h`<div class="item">${ic(ico)}<div class="corps"><div class="tit">${nom}</div><div class="sous">${!c.ok ? non : !actif ? 'Coupé dans les réglages' : oui}</div></div>${c.ok ? h`<button class="b petit" data-a="test" data-q="${k}">Tester</button>` : k === 'agenda' && s.abonnement ? h`<span class="etiq v">${ic('ok')}Relié</span>` : h`<span class="etiq">Pas relié</span>`}</div>`; })}</div></section>
      <div class="pile"><section class="carte"><header><h2>Relevés d'activité</h2>${info('Le document officiel de tes heures, publié chaque mois sur le site. Il sert à contrôler tes bulletins.')}</header>
        <p class="txt">${s.releves.n ? `${pl(s.releves.n, 'relevé')}, jusqu'à ${mois(s.releves.mois)}. ` : 'Aucun relevé récupéré. '}Je vais les chercher une fois par semaine.</p>
        <button class="b petit bloc" data-a="tache" data-n="releves">${ic('telecharger')}Aller les chercher maintenant</button></section>
      <section class="carte" data-tuto="version"><header><h2>Version</h2></header>
        ${v.disponible ? h`<div class="avis v">${ic('etoile')}<div><b>La version ${v.distante || 'suivante'} est sortie.</b> Tu as la ${v.locale}. Tes données et tes réglages ne bougent pas.${v.nouveautes && v.nouveautes.length ? h`<br>${v.nouveautes.slice(0, 4).join(', ')}.` : ''}<br><button class="b p petit" data-a="maj">Installer la mise à jour</button></div></div>`
          : h`<p class="txt">Tu as la version ${v.locale}${v.erreur ? `. Impossible de vérifier : ${v.erreur}` : v.vu ? ', c\'est la dernière.' : '.'}</p>${v.vu ? h`<p class="aide">Vérifié ${quand(v.vu)}</p>` : ''}<button class="b petit bloc" data-a="verifier-maj">${ic('version')}Chercher une mise à jour</button>`}</section></div></div>
    ${s.disque >= 88 ? h`<div class="avis ${s.disque >= 95 ? 'r' : 'a'} bloc">${ic('disque')}<div><b>Le disque du serveur est plein à ${s.disque} %.</b> À 100 %, la surveillance s'arrête.</div></div>` : ''}
    <section class="carte bloc"><header><h2>Journal</h2></header>${s.journal.length ? h`<div class="journal" tabindex="0">${[...s.journal].reverse().map(l => h`<div class="${l.n}"><time class="num">${jm(l.t)} ${l.t.slice(11, 16)}</time><span>${l.m}</span></div>`)}</div>` : h`<p class="txt">Le journal est vide.</p>`}</section>`;
}
function suivi(T) {
  if (!T || !T.nom || (T.etat !== 'en_cours' && T.fin && Date.now() / 1000 - T.fin > 300)) return '';
  const nom = { synchro: 'Synchro', releves: 'Récupération des relevés', maj: 'Mise à jour' }[T.nom];
  const e = { en_cours: ['', 'en cours, tu peux changer de page'], ok: ['v', 'terminée'], erreur: ['r', 'arrêtée sur une erreur'], occupe: ['a', 'déjà en cours ailleurs, attends une minute'] }[T.etat] || ['', ''];
  return h`<div class="suivi"><p class="txt" role="status"><span class="etiq ${e[0]} ${T.etat === 'en_cours' ? 'tourne' : ''}">${ic(T.etat === 'en_cours' ? 'synchro' : T.etat === 'ok' ? 'ok' : 'alerte')}${nom} ${e[1]}</span></p>
    ${T.lignes.length ? h`<div class="journal bloc">${T.lignes.map(l => h`<div style="display:block" class="${/^(ERROR|ERREUR)/.test(l) ? 'err' : ''}">${l}</div>`)}</div>` : ''}</div>`;
}
let minuteur = null;
async function lancerTache(nom) {
  try { E.serveur.tache = await api('/api/tache', { nom }); } catch (e) { return toast(e.message, true); }
  if (page !== 'synchro') toast('Synchro lancée, je te préviens quand c\'est fini');
  suivreTache();
}
function suivreTache() {
  clearTimeout(minuteur);
  const T = E.serveur.tache, en = T && T.etat === 'en_cours';
  $$('[data-a=synchro]').forEach(b => { b.classList.toggle('tourne', en); b.disabled = en; });
  const zone = $('#suivi'); if (zone) zone.innerHTML = sur(suivi(T));
  if (!en) return;
  minuteur = setTimeout(async () => {
    try {
      const t = await api('/api/tache');
      if (T.nom === 'maj') {
        if (t.demarrage !== E.serveur.demarrage) return location.reload();   // le serveur a redémarré avec le nouveau code
        T.attente = t.etat === 'ok' ? (T.attente || 0) + 1 : 0;
        if (t.etat === 'ok' && T.attente < 15) { T.lignes = t.lignes; return suivreTache(); }
      }
      E.serveur.tache = t;
      if (t.etat !== 'en_cours') {
        await charger(true);
        toast({ ok: 'Terminé, tout est à jour', occupe: 'Un passage était déjà en cours' }[t.etat] || (page === 'synchro' ? 'Ça n\'a pas marché' : 'Ça n\'a pas marché, regarde la page Synchro'), t.etat === 'erreur');
      }
    } catch { /* le serveur redémarre pendant une mise à jour : on réessaie */ }
    suivreTache();
  }, 1100);
}

/* ================================================================ RÉGLAGES */
const champ = k => E.reglages.schema.find(r => r.cle === k);
const valeur = k => k in ui.modifs ? ui.modifs[k] : E.reglages.valeurs[k];
const aff = v => typeof v === 'number' ? nb(v, 4) : v;
function vueReglages() {
  const R = E.reglages;
  return h`<form id="reglages" autocomplete="off">${R.sections.map(s => {
    const C = R.schema.filter(c => c.section === s.id), av = C.filter(c => c.avance);
    return h`<section class="carte ${s.id === 'paie' ? '' : 'bloc'}" data-tuto="r-${s.id}"><header><h2>${s.titre}</h2>${s.id === 'paie' && E.paie.suggestions.mois ? h`<button type="button" class="b petit droite" data-a="reprendre">${ic('recu')}Reprendre mon dernier bulletin</button>` : ''}</header>
      ${s.texte ? h`<p class="aide" style="margin:-8px 0 12px">${fr(s.texte)}</p>` : ''}${s.id === 'agenda' ? abonnement() : ''}<div class="champs">${C.filter(c => !c.avance).map(rendreChamp)}</div>
      ${av.length ? h`<details class="plus" ${ui['av_' + s.id] ? new Html('open') : ''} data-av="${s.id}"><summary>${ic('bas')}Plus de réglages</summary><div class="champs bloc">${av.map(rendreChamp)}</div></details>` : ''}
      ${s.id === 'paie' && R.periodes.length ? h`<h3 class="aide bloc">Changements de tarif enregistrés</h3><div class="liste bloc">${R.periodes.map(p => h`<div class="item">${ic('agenda')}<div class="corps"><div class="tit">À partir de ${mois(p.depuis)}</div>
        <div class="sous">${Object.entries(p.valeurs).map(([k, v]) => `${champ(k).libelle} ${champ(k).type === 'choix' ? champ(k).choix.find(c => c.v === v)?.t : aff(v)}${champ(k).unite ? '\u00a0' + champ(k).unite : ''}`).join(', ')}</div></div><button type="button" class="b petit" data-a="sup-periode" data-m="${p.depuis}">Supprimer</button></div>`)}</div>
        <p class="aide bloc">Les champs plus haut montrent le tarif valable aujourd'hui.</p>` : ''}</section>`; })}
    <section class="carte bloc"><header><h2>Mots de passe et webhooks</h2></header><p class="txt">Ils ne s'affichent pas ici, exprès : ils restent dans le fichier <b>.env</b> du serveur. Après une modification, pas besoin de redémarrer.</p>
      <button type="button" class="b petit bloc" data-a="sortir">${ic('sortir')}Me déconnecter</button></section>
    <div id="enreg">${barreEnreg()}</div></form>`;
}
/** Le planning dans l'agenda du téléphone, par une adresse secrète à coller. */
function abonnement() {
  const j = E.synchro.abonnement, chemin = `/agenda/${j}.ics`, ici = /^(localhost|127\.|\[::1)/.test(location.hostname);
  if (!j) return h`<div class="abo"><div><b>Dans l'agenda de ton téléphone</b><p class="aide">Tes postes et tes congés s'y affichent, et se mettent à jour tout seuls. Marche avec iPhone, Google Agenda et Outlook.</p></div>
    <button type="button" class="b" data-a="abo" data-q="creer">${ic('agenda')}Créer mon adresse</button></div>`;
  return h`<div class="abo ouvert"><div><b>L'adresse de ton agenda</b></div>
    <div class="copie"><input type="text" readonly value="${location.origin + chemin}" aria-label="Adresse de ton agenda" data-abo><button type="button" class="b p" data-a="copier">Copier</button></div>
    <ul><li><b>iPhone, iPad, Mac :</b> <a href="${'webcal://' + location.host + chemin}">touche ce lien sur l'appareil</a> et accepte l'abonnement.</li>
      <li><b>Google Agenda :</b> sur un ordinateur, « Autres agendas », le +, « À partir de l'URL », puis colle l'adresse. Il apparaît ensuite sur ton téléphone.</li></ul>
    <p class="aide">Google Agenda peut mettre une demi-journée à voir un changement, et ignorer les rappels : pour la dernière minute, fie-toi aux alertes. Cette adresse ouvre ton planning sans mot de passe, garde-la pour toi.${ici ? ' Ici tu passes par un tunnel : ouvre le dashboard avec l\'adresse de ton serveur avant de copier.' : ''}</p>
    <button type="button" class="b petit" data-a="abo" data-q="supprimer">Supprimer cette adresse</button></div>`;
}
function rendreChamp(c) {
  const v = valeur(c.cle), id = 'c-' + c.cle, ch = c.cle in ui.modifs ? 'change' : '', texte = h`${c.libelle}${c.aide ? h`<small>${fr(c.aide)}</small>` : ''}`;
  if (c.type === 'bool') return h`<div class="champ ${ch}" data-champ="${c.cle}"><label for="${id}">${texte}</label><span class="inter"><input type="checkbox" role="switch" id="${id}" name="${c.cle}" ${v ? new Html('checked') : ''}><span></span></span></div>`;
  if (c.type === 'choix') return h`<div class="champ longue ${ch}" data-champ="${c.cle}"><label for="${id}">${texte}</label><span class="saisie"><select id="${id}" name="${c.cle}">${c.choix.map(o => h`<option value="${o.v}" ${String(v) === o.v ? new Html('selected') : ''}>${o.t}</option>`)}</select></span></div>`;
  const lg = c.type === 'texte' || c.type === 'minutes' || c.type === 'date';
  return h`<div class="champ ${lg ? 'longue' : ''} ${ch}" data-champ="${c.cle}"><label for="${id}">${texte}</label><span class="saisie ${lg ? 'long' : ''}"><input id="${id}" name="${c.cle}" type="${c.type === 'date' ? 'date' : 'text'}" ${c.type === 'nombre' ? new Html('inputmode="decimal"') : c.type === 'entier' ? new Html('inputmode="numeric"') : ''} value="${aff(v)}">${c.unite ? h`<span class="u">${c.unite}</span>` : lg ? '' : h`<span class="u"></span>`}</span></div>`;
}
function barreEnreg() {
  const K = Object.keys(ui.modifs);
  if (!K.length) return '';
  const dates = K.some(k => champ(k).date_effet), a = E.aujourdhui, L = [];
  for (let i = -13; i <= 3; i++) { const d = jour(a.slice(0, 7) + '-01'); d.setMonth(d.getMonth() + i); L.push(isoDe(d).slice(0, 7)); }
  if (ui.depuis === null) ui.depuis = E.paie.configuree ? a.slice(0, 7) : '';
  return h`<div class="barre-enreg" role="region" aria-label="Enregistrement"><div class="mots">${pl(K.length, 'réglage modifié', 'réglages modifiés')}</div>
    ${dates ? h`<label class="ligne-date">Tarif valable<select data-depuis><option value="" ${ui.depuis === '' ? new Html('selected') : ''}>pour tous les mois</option>${L.reverse().map(m => h`<option value="${m}" ${ui.depuis === m ? new Html('selected') : ''}>à partir de ${mois(m)}</option>`)}</select></label>` : ''}
    <button type="button" class="b" data-a="annuler">Annuler</button><button type="submit" class="b p">${ic('enregistrer')}Enregistrer</button></div>`;
}
function noter(k, v) {
  const c = champ(k), base = E.reglages.valeurs[k];
  const norm = x => c.type === 'nombre' || c.type === 'entier' ? parseFloat(String(x).replace(/\s/g, '').replace(',', '.')) : x;
  if (norm(v) === norm(base)) delete ui.modifs[k]; else ui.modifs[k] = v;
  $(`[data-champ="${k}"]`)?.classList.toggle('change', k in ui.modifs);
  const z = $('#enreg'); if (z) z.innerHTML = sur(barreEnreg());
}
async function enregistrer() {
  const K = Object.keys(ui.modifs), dates = K.some(k => champ(k).date_effet);
  try {
    E = await api('/api/reglages', { valeurs: ui.modifs, depuis: dates && ui.depuis ? ui.depuis : null });
    ui.modifs = {}; ui.depuis = null;
    rendre();
    toast('Réglages enregistrés');
  } catch (e) { toast(e.message, true); }
}
function reprendre() {
  const S = E.paie.suggestions;
  if (!S.mois) return;
  const D = Object.entries(S.differences);
  if (!D.length) return toast('Tes barèmes sont déjà ceux de ton bulletin');
  D.forEach(([k, v]) => { ui.modifs[k] = v; });
  ui.depuis = '';
  ui.av_paie = D.some(([k]) => champ(k).avance) || ui.av_paie;
  aller('reglages');
  toast(`${pl(D.length, 'valeur reprise', 'valeurs reprises')} : vérifie, puis enregistre`);
}

/* ========================================================== VISITE GUIDÉE */
const VISITE = [
  { p: 'planning', t: 'Bienvenue sur ton dashboard', x: ['Il surveille ton planning, estime ta paie et garde tes notes de service. Je te fais visiter en deux minutes.'] },
  { p: 'planning', s: ['.cote nav', '.onglets'], t: 'Tout est rangé en six pages', x: ['Planning, Paie, Notes et Statistiques pour tous les jours. Synchro et Réglages quand tu en as besoin.'] },
  { p: 'planning', s: '[data-tuto=poste]', t: 'Ta prochaine prise de poste', x: ['Quand tu reprends, et tes 7 prochains jours. Les zones sombres sont les heures de nuit, celles qui sont majorées.'] },
  { p: 'planning', s: '[data-tuto=calendrier]', t: 'Ton calendrier', x: ['Une couleur par type de poste. Touche un jour pour voir ses heures, ses codes et tout ce qui a changé.'] },
  { p: 'planning', m: 'limite', s: '.limite', t: 'La ligne rouge', x: ['Au-dessus, c\'est ton vrai planning publié. En dessous, en pointillés, c\'est ma prédiction : pratique pour s\'organiser, mais rien n\'est garanti.'] },
  { p: 'planning', s: '[data-tuto=changements]', t: 'Ce qui a bougé', x: ['Chaque changement, avec l\'heure où je l\'ai vu. S\'il tombe à moins de 48 h de ta prise de poste, c\'est écrit : utile pour la prime de décalage.'] },
  { p: 'paie', s: '[data-tuto=net]', t: 'Ton prochain salaire', x: ['Le net estimé du prochain bulletin. Il paie ton salaire de base, plus les nuits, dimanches et paniers du mois d\'avant.'] },
  { p: 'paie', s: '[data-tuto=detail]', t: 'D\'où sort ce chiffre', x: ['Ligne par ligne, comme sur un bulletin. Touche un petit « i » quand un mot n\'est pas clair.'] },
  { p: 'paie', s: ['[data-tuto=controle]', '[data-tuto=bulletin]'], t: 'Le contrôle de tes bulletins', x: ['Je compare ce qu\'on t\'a payé avec tes heures officielles. En vert, rien à dire. En rouge, il y a quelque chose à réclamer, et je te dis quoi.'] },
  { p: 'notes', s: ['[data-tuto=notes]', '#page'], t: 'Les notes de service', x: ['Elles arrivent ici toutes seules, avec leur PDF. Tu peux chercher un mot ou filtrer par sujet.'] },
  { p: 'synchro', s: '[data-tuto=synchro]', t: 'Tu veux vérifier tout de suite ?', x: ['Je passe tout seul plusieurs fois par jour. Ce bouton lance un passage immédiatement.'] },
  { p: 'reglages', s: '[data-tuto=r-paie]', t: 'Le plus important : tes barèmes', x: ['Coefficient, taux, mutuelle, transport : recopie ton bulletin, chacun a les siens. Sans ça, l\'estimation ne sera pas la tienne.', 'Quand un tarif change, tu choisis à partir de quel mois.'] },
  { p: 'planning', s: '#aide', t: 'Voilà, à toi de jouer', x: ['Un doute plus tard ? Le bouton « ? » relance la visite, en entier ou juste pour la page où tu es.'] },
];
const visite = { on: false, i: 0, pas: [], cible: null };
function lancerVisite(seulement) {
  $('#menu-aide')?.remove();
  visite.pas = seulement ? VISITE.filter(e => e.p === page && e.s && !(Array.isArray(e.s) && e.s[0] === '.cote nav') && e.s !== '#aide') : VISITE;
  if (!visite.pas.length) return;
  visite.on = true; visite.i = 0; visite.retour = document.activeElement;
  $('#visite').hidden = false;
  etape();
}
function finVisite() {
  visite.on = false; visite.cible = null;
  $('#visite').hidden = true; $('#visite').innerHTML = '';
  memoire.ecrire('visite', E.synchro.version.locale);
  visite.retour?.focus?.();
}
const visible = e => e && e.getClientRects().length > 0;
function trouver(s) { for (const x of [].concat(s || [])) { const e = $$(x).find(visible); if (e) return e; } return null; }
function etape() {
  const e = visite.pas[visite.i];
  if (e.m === 'limite') { const p = E.planning.publie_jusque; if (p) ui.mois = p.slice(0, 7); }
  if (page !== e.p) { page = e.p; history.replaceState(null, '', '#' + page); rendre(); } else if (e.m) rendre();
  visite.cible = trouver(e.s);
  if (e.s && !visite.cible) { if (visite.i < visite.pas.length - 1) { visite.i++; return etape(); } return finVisite(); }
  const n = visite.pas.length, fin = visite.i === n - 1;
  $('#visite').innerHTML = sur(h`<div class="voile"></div><div class="trou"></div><div class="guide" role="dialog" aria-modal="true" aria-labelledby="g-t"><h2 id="g-t">${fr(e.t)}</h2>${e.x.map(p => h`<p>${fr(p)}</p>`)}
    <div class="pas"><span class="avance" role="img" aria-label="Étape ${visite.i + 1} sur ${n}"><i style="width:${100 * (visite.i + 1) / n}%"></i></span></div>
    <div class="pas">${fin ? '' : h`<button class="passer" data-a="v-fin">Passer</button>`}<span style="flex:1"></span>${visite.i ? h`<button class="b" data-a="v-avant">Précédent</button>` : ''}<button class="b p" data-a="${fin ? 'v-fin' : 'v-apres'}">${fin ? 'Terminer' : visite.i ? 'Suivant' : 'C\'est parti'}</button></div></div>`);
  if (visite.cible) visite.cible.scrollIntoView({ block: visite.cible.offsetHeight > innerHeight * .55 ? 'start' : 'center' }); else scrollTo(0, 0);
  placer();
  $('#visite .b.p').focus({ preventScroll: true });
}
function placer() {
  if (!visite.on) return;
  const t = $('#visite .trou'), g = $('#visite .guide');
  if (!t) return;
  const gh = g.offsetHeight, gw = g.offsetWidth, mobile = innerWidth <= 900, bas = mobile ? ($('.onglets').offsetHeight || 0) : 0;
  if (!visite.cible) {
    t.className = 'trou plein'; Object.assign(t.style, { left: '50%', top: '50%', width: '0', height: '0' });
    Object.assign(g.style, { left: (innerWidth - gw) / 2 + 'px', top: Math.max(16, (innerHeight - gh) / 2) + 'px' });
    return;
  }
  const r = visite.cible.getBoundingClientRect(), m = 7;
  const libre = visite.cible.closest('.onglets') ? 0 : bas;
  const haut = Math.max(6, r.top - m), fond = Math.min(innerHeight - libre - 6, r.bottom + m), g0 = Math.max(6, r.left - m), d0 = Math.min(innerWidth - 6, r.right + m);
  Object.assign(t.style, { left: g0 + 'px', top: haut + 'px', width: d0 - g0 + 'px', height: Math.max(0, fond - haut) + 'px' });
  let x = Math.min(Math.max(12, r.left + r.width / 2 - gw / 2), innerWidth - gw - 12), y;
  if (innerHeight - bas - fond > gh + 20) y = fond + 13;
  else if (haut > gh + 20) y = haut - gh - 13;
  else if (!mobile && innerWidth - d0 > gw + 24) { x = d0 + 14; y = Math.min(Math.max(12, haut), innerHeight - gh - 12); }
  else if (!mobile && g0 > gw + 24) { x = g0 - gw - 14; y = Math.min(Math.max(12, haut), innerHeight - gh - 12); }
  else y = innerHeight - gh - bas - 12;                      // grande cible : la bulle se pose en bas
  Object.assign(g.style, { left: x + 'px', top: y + 'px' });
}

/* ================================================== bulles, toast, actions */
let toastT = null;
function toast(texte, erreur) {
  const z = $('#toast');
  z.className = 'toast' + (erreur ? ' err' : ''); z.hidden = false;
  z.innerHTML = sur(h`${ic(erreur ? 'alerte' : 'ok')}<span>${fr(texte)}</span>`);
  clearTimeout(toastT); toastT = setTimeout(() => { z.hidden = true; }, erreur ? 6000 : 3500);
}
let bulleDe = null;
function montrerBulle(el) {
  cacherBulle();
  const c = bulles[el.dataset.b]; if (!c) return;
  const b = document.createElement('div'); b.className = 'bulle'; b.setAttribute('role', 'tooltip'); b.innerHTML = c.s;
  document.body.append(b);
  const r = el.getBoundingClientRect(), w = b.offsetWidth, ht = b.offsetHeight;
  b.style.left = Math.min(Math.max(12, r.left + r.width / 2 - w / 2), innerWidth - w - 12) + scrollX + 'px';
  b.style.top = (r.top - ht - 9 > 8 ? r.top - ht - 9 : r.bottom + 9) + scrollY + 'px';
  bulleDe = el; if (el.classList.contains('info')) el.setAttribute('aria-expanded', 'true');
}
function cacherBulle() { $$('.bulle').forEach(b => b.remove()); bulleDe?.removeAttribute('aria-expanded'); bulleDe = null; }

function poserSurligne() { suivreTache(); }
function aller(p) {
  if (!PAGES[p]) p = 'planning';
  page = p; history.replaceState(null, '', '#' + p); memoire.ecrire('page', p);
  rendre(); scrollTo(0, 0);
}

const ACTIONS = {
  recharger: () => charger(),
  fiche: t => ouvrirFiche(t.dataset.d),
  fermer: () => $('#fiche').close(),
  mois: t => { ui.mois = t.dataset.m; rendre(); },
  'tous-modifs': () => { ui.tousModifs = !ui.tousModifs; rendre(); },
  'tous-ctrl': () => { ui.tousCtrl = !ui.tousCtrl; rendre(); },
  prev: t => { ui.prev = +t.dataset.i; rendre(); },
  filtre: t => { ui.filtre = t.dataset.f; rendre(); },
  synchro: () => lancerTache('synchro'),
  tache: t => lancerTache(t.dataset.n),
  maj: () => lancerTache('maj'),
  async 'verifier-maj'(t) {
    t.disabled = true;
    try { E.synchro.version = await api('/api/version', {}); rendre(); if (!E.synchro.version.disponible && !E.synchro.version.erreur) toast('Tu as déjà la dernière version'); } catch (e) { toast(e.message, true); t.disabled = false; }
  },
  async test(t) {
    const lib = t.textContent; t.disabled = true; t.textContent = 'Test…';
    try { const r = await api('/api/test', { quoi: t.dataset.q }); toast(r.message, !r.ok); } catch (e) { toast(e.message, true); }
    t.disabled = false; t.textContent = lib;
  },
  reprendre,
  async 'sup-periode'(t) {
    t.disabled = true;
    try { E = await api('/api/reglages', { supprimer: t.dataset.m }); rendre(); toast('Changement supprimé, l\'ancien tarif s\'applique'); } catch (e) { toast(e.message, true); t.disabled = false; }
  },
  async abo(t) {
    t.disabled = true;
    try { E = await api('/api/agenda', { action: t.dataset.q }); rendre(); toast(t.dataset.q === 'creer' ? 'Adresse créée, copie-la dans ton agenda' : 'Adresse supprimée, elle ne marche plus'); } catch (e) { toast(e.message, true); t.disabled = false; }
  },
  async copier() {
    const z = $('[data-abo]'); z.focus(); z.select(); z.setSelectionRange(0, 999);
    let ok = false;
    try { await navigator.clipboard.writeText(z.value); ok = true; } catch { try { ok = document.execCommand('copy'); } catch { /* à copier à la main */ } }
    toast(ok ? 'Adresse copiée' : 'Appuie longtemps sur l\'adresse pour la copier', !ok);
  },
  annuler: () => { ui.modifs = {}; ui.depuis = null; rendre(); },
  async sortir() { try { await api('/api/deconnexion', {}); } finally { location.href = '/connexion'; } },
  aide(t) {
    const deja = $('#menu-aide'); if (deja) return deja.remove();
    const m = document.createElement('div'); m.id = 'menu-aide'; m.className = 'menu-aide';
    const pas = VISITE.some(e => e.p === page && e.s);
    m.innerHTML = sur(h`${pas ? h`<button data-a="v-page">${ic('info')}<span>Expliquer cette page<small>${PAGES[page][0]}</small></span></button>` : ''}<button data-a="v-tout">${ic('visite')}<span>Refaire toute la visite<small>deux minutes</small></span></button>`);
    t.parentElement.style.position = 'relative'; t.after(m); $('button', m).focus();
  },
  'v-page': () => lancerVisite(true), 'v-tout': () => lancerVisite(false),
  'v-apres': () => { visite.i++; etape(); }, 'v-avant': () => { visite.i--; etape(); }, 'v-fin': finVisite,
};

document.addEventListener('click', e => {
  if (!e.target.closest('#menu-aide, #aide')) $('#menu-aide')?.remove();
  const i = e.target.closest('.info');
  if (i) { e.preventDefault(); e.stopPropagation(); return bulleDe === i && i.dataset.fixe ? cacherBulle() : (montrerBulle(i), i.dataset.fixe = 1); }
  if (e.target === $('#fiche')) $('#fiche').close();
  const t = e.target.closest('[data-a]');
  if (t && !t.disabled) { e.preventDefault(); ACTIONS[t.dataset.a]?.(t); }
  else if (!e.target.closest('[data-b]')) cacherBulle();
});
document.addEventListener('pointerover', e => { const t = e.target.closest('[data-b]'); if (t && t !== bulleDe) montrerBulle(t); else if (!t && bulleDe) cacherBulle(); });
document.addEventListener('focusin', e => { const t = e.target.closest('[data-b]'); if (t && t.matches(':focus-visible')) montrerBulle(t); });
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { cacherBulle(); $('#menu-aide')?.remove(); if (visite.on) finVisite(); }
  if (visite.on) {
    if (e.key === 'ArrowRight') $('#visite .b.p')?.click();
    if (e.key === 'ArrowLeft' && visite.i) ACTIONS['v-avant']();
    if (e.key === 'Tab') { const b = $$('#visite button'), k = b.indexOf(document.activeElement); e.preventDefault(); b[(k + (e.shiftKey ? b.length - 1 : 1)) % b.length].focus(); }
  }
});
document.addEventListener('input', e => {
  const t = e.target;
  if (t.matches('[data-cherche]')) { ui.cherche = t.value; $('#liste-notes').innerHTML = sur(listeNotes()); }
  else if (t.matches('[data-depuis]')) ui.depuis = t.value;
  else if (t.form?.id === 'reglages' && t.name) {
    noter(t.name, t.type === 'checkbox' ? t.checked : t.value);
    if (t.name === 'COEF') { const o = champ('COEF').choix.find(c => c.v === t.value); if (o?.taux) { $('#c-TAUX_HORAIRE').value = aff(o.taux); noter('TAUX_HORAIRE', String(o.taux)); } }
  }
});
document.addEventListener('submit', e => { if (e.target.id === 'reglages') { e.preventDefault(); enregistrer(); } });
document.addEventListener('toggle', e => { if (e.target.dataset?.av) ui['av_' + e.target.dataset.av] = e.target.open; }, true);

async function envoyerBulletin(f) {
  if (!f) return;
  if (f.size > 5 * 1024 * 1024) return toast('Ce fichier est trop gros pour un bulletin', true);
  toast('Lecture du bulletin…');
  try {
    const r = await api('/api/bulletin', f, { type: 'application/pdf' });
    E = r.etat; rendre(); toast(`Bulletin de ${mois(r.mois)} ajouté`);
  } catch (e) { toast(e.message, true); }
}
document.addEventListener('change', e => { if (e.target.matches('[data-bulletin]')) envoyerBulletin(e.target.files[0]); });
['dragover', 'dragleave', 'drop'].forEach(n => document.addEventListener(n, e => {
  const d = e.target.closest?.('[data-depot]');
  if (n !== 'dragleave') e.preventDefault();
  if (d) { d.classList.toggle('dessus', n === 'dragover'); if (n === 'drop') envoyerBulletin(e.dataTransfer.files[0]); }
}));

addEventListener('hashchange', () => { const p = location.hash.slice(1); if (p !== page && PAGES[p]) aller(p); });
addEventListener('resize', () => { cacherBulle(); placer(); });
addEventListener('scroll', () => { if (visite.on) placer(); }, { passive: true });
document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - chargeLe > 60000) rafraichir(); });
setInterval(rafraichir, 5 * 60000);
function rafraichir() {
  if (document.hidden || visite.on || $('#fiche').open || Object.keys(ui.modifs).length || E?.serveur.tache.etat === 'en_cours') return;
  charger(true);
}

/* --------------------------------------------------------------- démarrage */
(async () => {
  const h0 = location.hash.slice(1);
  page = PAGES[h0] ? h0 : PAGES[memoire.lire('page')] ? memoire.lire('page') : 'planning';
  await charger();
  if (!E) return;
  if (!memoire.lire('notes_vues') && E.notes[0]?.quand) memoire.ecrire('notes_vues', E.notes[0].quand);
  if (!memoire.lire('visite') && !new URLSearchParams(location.search).has('sansvisite')) { if (page !== 'planning') aller('planning'); lancerVisite(false); }
})();

})();
