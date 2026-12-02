document.addEventListener('DOMContentLoaded', () => {
  // --- TABS LOGIC ---
  const tabBtns = document.querySelectorAll('.tool-tab-btn');
  const tabPanes = document.querySelectorAll('.tool-tab-pane');

  tabBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      // Deactivate all
      tabBtns.forEach(b => {
        b.classList.remove('active');
        b.style.background = 'transparent';
        b.style.color = 'var(--c-text-muted)';
        b.style.border = '1px solid transparent';
      });
      tabPanes.forEach(p => p.style.display = 'none');

      // Activate clicked
      btn.classList.add('active');
      btn.style.background = 'var(--c-accent-dim)';
      btn.style.color = 'var(--c-accent)';
      btn.style.border = '1px solid var(--c-accent)';
      
      const targetId = btn.getAttribute('data-target');
      document.getElementById(targetId).style.display = 'block';
    });
  });

  // --- CERTIFICATE DECODER LOGIC ---
  const decodeBtn = document.getElementById('decode-btn');
  const certInput = document.getElementById('cert-input');
  const resultsDiv = document.getElementById('cert-results');
  
  const els = {
    status: document.getElementById('cert-status'),
    cn: document.getElementById('cert-cn'),
    sans: document.getElementById('cert-sans'),
    org: document.getElementById('cert-org'),
    ou: document.getElementById('cert-ou'),
    locality: document.getElementById('cert-locality'),
    state: document.getElementById('cert-state'),
    country: document.getElementById('cert-country'),
    subject: document.getElementById('cert-subject'),
    issuer: document.getElementById('cert-issuer'),
    validFrom: document.getElementById('cert-valid-from'),
    validTo: document.getElementById('cert-valid-to'),
    daysLeft: document.getElementById('cert-days-left'),
    serial: document.getElementById('cert-serial'),
    sigAlg: document.getElementById('cert-sig-alg'),
  };

  // Helper: get a specific attribute value from cert subject/issuer by shortName
  function getAttr(attrs, shortName) {
    const attr = attrs.find(a => a.shortName === shortName || a.name === shortName);
    return attr ? attr.value : '';
  }

  // Helper: format date as "Month Day, Year"
  function formatDate(date) {
    const months = ['January','February','March','April','May','June',
                    'July','August','September','October','November','December'];
    return `${months[date.getMonth()]} ${date.getDate()}, ${date.getFullYear()}`;
  }

  // Helper: format all attributes into a single DN string
  function formatDN(attrs) {
    return attrs.map(a => `${a.shortName || a.name}=${a.value}`).join(', ');
  }

  // OID to human-readable signature algorithm mapping
  const sigAlgNames = {
    '1.2.840.113549.1.1.5': 'SHA-1 with RSA (sha1WithRSAEncryption)',
    '1.2.840.113549.1.1.11': 'SHA-256 with RSA (sha256WithRSAEncryption)',
    '1.2.840.113549.1.1.12': 'SHA-384 with RSA (sha384WithRSAEncryption)',
    '1.2.840.113549.1.1.13': 'SHA-512 with RSA (sha512WithRSAEncryption)',
    '1.2.840.10045.4.3.2': 'ECDSA with SHA-256',
    '1.2.840.10045.4.3.3': 'ECDSA with SHA-384',
    '1.2.840.10045.4.3.4': 'ECDSA with SHA-512',
  };

  decodeBtn.addEventListener('click', () => {
    const pem = certInput.value.trim();
    if (!pem) return;

    try {
      if (typeof forge === 'undefined') {
        throw new Error('Parsing library not loaded. Please check your connection.');
      }

      // Convert PEM to Forge Certificate Object
      const cert = forge.pki.certificateFromPem(pem);
      const subjectAttrs = cert.subject.attributes;
      const issuerAttrs = cert.issuer.attributes;

      // Individual subject fields
      els.cn.textContent = getAttr(subjectAttrs, 'CN') || 'N/A';
      els.org.textContent = getAttr(subjectAttrs, 'O') || '';
      els.ou.textContent = getAttr(subjectAttrs, 'OU') || '';
      els.locality.textContent = getAttr(subjectAttrs, 'L') || '';
      els.state.textContent = getAttr(subjectAttrs, 'ST') || '';
      els.country.textContent = getAttr(subjectAttrs, 'C') || '';

      // Full DN strings
      els.subject.textContent = formatDN(subjectAttrs) || 'N/A';
      els.issuer.textContent = formatDN(issuerAttrs) || 'N/A';

      // Parse SANs
      let sansStr = '';
      const altNamesExt = cert.getExtension('subjectAltName');
      if (altNamesExt && altNamesExt.altNames) {
        sansStr = altNamesExt.altNames.map(san => san.value).join(', ');
      }
      els.sans.textContent = sansStr;

      // Parse Validity with human-readable format
      els.validFrom.textContent = formatDate(cert.validity.notBefore);
      els.validTo.textContent = formatDate(cert.validity.notAfter);
      
      const now = new Date();
      const daysLeft = Math.ceil((cert.validity.notAfter - now) / (1000 * 60 * 60 * 24));
      
      if (daysLeft < 0) {
        els.daysLeft.textContent = ` (Expired ${Math.abs(daysLeft)} days ago)`;
        els.daysLeft.style.color = 'var(--c-red)';
      } else if (daysLeft < 30) {
        els.daysLeft.textContent = ` (Expires in ${daysLeft} days)`;
        els.daysLeft.style.color = 'var(--c-amber)';
      } else {
        els.daysLeft.textContent = ` (Expires in ${daysLeft} days)`;
        els.daysLeft.style.color = 'var(--c-green)';
      }

      // Serial Number
      els.serial.textContent = cert.serialNumber || 'N/A';

      // Signature Algorithm — map OID to readable name
      const oid = cert.siginfo ? cert.siginfo.algorithmOid : '';
      els.sigAlg.textContent = sigAlgNames[oid] || oid || 'N/A';

      els.status.textContent = 'VALID FORMAT';
      els.status.className = 'bento-status status-green';
      resultsDiv.style.display = 'block';

      // Scroll to results
      resultsDiv.scrollIntoView({ behavior: 'smooth', block: 'start' });

    } catch (err) {
      console.error(err);
      els.status.textContent = 'INVALID PEM';
      els.status.className = 'bento-status status-red';
      
      els.cn.textContent = err.message || 'Failed to parse certificate';
      els.sans.textContent = '';
      els.org.textContent = '';
      els.ou.textContent = '';
      els.locality.textContent = '';
      els.state.textContent = '';
      els.country.textContent = '';
      els.subject.textContent = '';
      els.issuer.textContent = '';
      els.validFrom.textContent = '';
      els.validTo.textContent = '';
      els.daysLeft.textContent = '';
      els.serial.textContent = '';
      els.sigAlg.textContent = '';

      resultsDiv.style.display = 'block';
    }
  });

  // --- MACHINE KEY GENERATOR LOGIC ---
  const mkPresetBtns = document.querySelectorAll('#mk-preset-group .tool-pill-btn');
  const mkValBtns = document.querySelectorAll('#mk-val-group .tool-pill-btn');
  const mkDecBtns = document.querySelectorAll('#mk-dec-group .tool-pill-btn');
  
  const mkValInfo = document.getElementById('mk-val-info');
  const mkDecInfo = document.getElementById('mk-dec-info');
  const mkGenerateBtn = document.getElementById('mk-generate-btn');
  const mkClearBtn = document.getElementById('mk-clear-btn');
  
  const mkResultsPanel = document.getElementById('mk-results-panel');
  const mkXmlOutput = document.getElementById('mk-xml-output');
  const mkValKeyBox = document.getElementById('mk-val-key-box');
  const mkDecKeyBox = document.getElementById('mk-dec-key-box');
  const mkValKeyCount = document.getElementById('mk-val-key-count');
  const mkDecKeyCount = document.getElementById('mk-dec-key-count');

  const mkCopyXmlBtn = document.getElementById('mk-copy-xml-btn');
  const mkCopyValBtn = document.getElementById('mk-copy-val-btn');
  const mkCopyDecBtn = document.getElementById('mk-copy-dec-btn');

  let selectedValidation = 'HMACSHA256';
  let selectedValBytes = 64;
  let selectedDecryption = 'AES';
  let selectedDecBytes = 32;
  let currentPreset = 'net45';

  // Helper: Secure Random Hex Generator (100% In-Browser Cryptography)
  function generateSecureHex(byteLength) {
    const bytes = new Uint8Array(byteLength);
    window.crypto.getRandomValues(bytes);
    let hex = '';
    for (let i = 0; i < bytes.length; i++) {
      hex += bytes[i].toString(16).padStart(2, '0');
    }
    return hex.toUpperCase();
  }

  // Update dynamic info labels
  function updateInfoLabels() {
    if (mkValInfo) {
      mkValInfo.textContent = `(${selectedValBytes} Bytes · ${selectedValBytes * 2} Hex Characters)`;
    }
    if (mkDecInfo) {
      mkDecInfo.textContent = `(${selectedDecBytes} Bytes · ${selectedDecBytes * 2} Hex Characters)`;
    }
  }

  // Handle Preset Clicks
  mkPresetBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      mkPresetBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentPreset = btn.getAttribute('data-preset');

      if (currentPreset === 'net45') {
        selectValidation('HMACSHA256', 64);
        selectDecryption('AES', 32);
      } else if (currentPreset === 'net20') {
        selectValidation('SHA1', 64);
        selectDecryption('AES', 32);
      } else if (currentPreset === 'net11') {
        selectValidation('SHA1', 64);
        selectDecryption('3DES', 24);
      }
    });
  });

  function selectValidation(valName, bytes) {
    selectedValidation = valName;
    selectedValBytes = bytes;
    mkValBtns.forEach(b => {
      if (b.getAttribute('data-val') === valName && parseInt(b.getAttribute('data-bytes'), 10) === bytes) {
        b.classList.add('active');
      } else {
        b.classList.remove('active');
      }
    });
    updateInfoLabels();
  }

  function selectDecryption(decName, bytes) {
    selectedDecryption = decName;
    selectedDecBytes = bytes;
    mkDecBtns.forEach(b => {
      if (b.getAttribute('data-dec') === decName && parseInt(b.getAttribute('data-bytes'), 10) === bytes) {
        b.classList.add('active');
      } else {
        b.classList.remove('active');
      }
    });
    updateInfoLabels();
  }

  // Handle Validation selection
  mkValBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      selectValidation(btn.getAttribute('data-val'), parseInt(btn.getAttribute('data-bytes'), 10));
      mkPresetBtns.forEach(b => b.classList.remove('active'));
      const customBtn = document.querySelector('#mk-preset-group [data-preset="custom"]');
      if (customBtn) customBtn.classList.add('active');
      currentPreset = 'custom';
    });
  });

  // Handle Decryption selection
  mkDecBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      selectDecryption(btn.getAttribute('data-dec'), parseInt(btn.getAttribute('data-bytes'), 10));
      mkPresetBtns.forEach(b => b.classList.remove('active'));
      const customBtn = document.querySelector('#mk-preset-group [data-preset="custom"]');
      if (customBtn) customBtn.classList.add('active');
      currentPreset = 'custom';
    });
  });

  // Generate Action
  if (mkGenerateBtn) {
    mkGenerateBtn.addEventListener('click', () => {
      const valKey = generateSecureHex(selectedValBytes);
      const decKey = generateSecureHex(selectedDecBytes);

      const xmlSnippet = `<!-- Place inside <system.web> in your web.config -->\n<machineKey \n  validationKey="${valKey}" \n  decryptionKey="${decKey}" \n  validation="${selectedValidation}" \n  decryption="${selectedDecryption}" \n/>`;

      if (mkXmlOutput) mkXmlOutput.textContent = xmlSnippet;
      if (mkValKeyBox) mkValKeyBox.textContent = valKey;
      if (mkDecKeyBox) mkDecKeyBox.textContent = decKey;

      if (mkValKeyCount) mkValKeyCount.textContent = `(${selectedValBytes * 2} Hex · ${selectedValBytes} Bytes)`;
      if (mkDecKeyCount) mkDecKeyCount.textContent = `(${selectedDecBytes * 2} Hex · ${selectedDecBytes} Bytes)`;

      if (mkResultsPanel) {
        mkResultsPanel.style.display = 'block';
        mkResultsPanel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  // Clear Memory Action
  if (mkClearBtn) {
    mkClearBtn.addEventListener('click', () => {
      if (mkXmlOutput) mkXmlOutput.textContent = '';
      if (mkValKeyBox) mkValKeyBox.textContent = '';
      if (mkDecKeyBox) mkDecKeyBox.textContent = '';
      if (mkResultsPanel) mkResultsPanel.style.display = 'none';
    });
  }

  // Copy helper with feedback
  function copyWithFeedback(buttonEl, textToCopy) {
    if (!textToCopy) return;
    navigator.clipboard.writeText(textToCopy).then(() => {
      const originalHtml = buttonEl.innerHTML;
      buttonEl.innerHTML = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg> <span style="color:var(--c-green)">Copied!</span>`;
      setTimeout(() => {
        buttonEl.innerHTML = originalHtml;
      }, 2000);
    }).catch(err => {
      console.error('Copy failed:', err);
    });
  }

  // File download helper
  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 200);
  }

  function downloadTextFile(text, filename, mimeType = 'text/plain;charset=utf-8') {
    const blob = new Blob([text], { type: mimeType });
    downloadBlob(blob, filename);
  }

  if (mkCopyXmlBtn) {
    mkCopyXmlBtn.addEventListener('click', () => {
      if (mkXmlOutput) copyWithFeedback(mkCopyXmlBtn, mkXmlOutput.textContent);
    });
  }

  if (mkCopyValBtn) {
    mkCopyValBtn.addEventListener('click', () => {
      if (mkValKeyBox) copyWithFeedback(mkCopyValBtn, mkValKeyBox.textContent);
    });
  }

  if (mkCopyDecBtn) {
    mkCopyDecBtn.addEventListener('click', () => {
      if (mkDecKeyBox) copyWithFeedback(mkCopyDecBtn, mkDecKeyBox.textContent);
    });
  }


  // ============================================================
  // ─── TAB: SSL CERTIFICATE & CSR GENERATOR LOGIC ─────────────
  // ============================================================
  const cgModeBtns = document.querySelectorAll('#cg-mode-group .tool-pill-btn');
  const cgKeysizeBtns = document.querySelectorAll('#cg-keysize-group .tool-pill-btn');
  const cgValidityContainer = document.getElementById('cg-validity-container');
  const cgPfxPassGroup = document.getElementById('cg-pfx-pass-group');
  const cgGenerateBtn = document.getElementById('cg-generate-btn');
  const cgGenerateBtnText = document.getElementById('cg-generate-btn-text');
  const cgClearBtn = document.getElementById('cg-clear-btn');
  
  const cgResultsPanel = document.getElementById('cg-results-panel');
  const cgStatusBadge = document.getElementById('cg-status-badge');
  const cgTabBtns = document.querySelectorAll('.cert-subnav-btn[data-cg-tab]');
  const cgSubpanes = document.querySelectorAll('.cg-subpane');

  const cgNavCert = document.getElementById('cg-nav-cert');
  const cgNavCsr = document.getElementById('cg-nav-csr');
  const cgNavPfx = document.getElementById('cg-nav-pfx');

  const cgCertOutput = document.getElementById('cg-cert-output');
  const cgKeyOutput = document.getElementById('cg-key-output');
  const cgCsrOutput = document.getElementById('cg-csr-output');
  const cgBundleOutput = document.getElementById('cg-bundle-output');
  const cgPfxPassDisplay = document.getElementById('cg-pfx-pass-display');

  const cgCopyCertBtn = document.getElementById('cg-copy-cert-btn');
  const cgDownloadCertBtn = document.getElementById('cg-download-cert-btn');
  const cgCopyKeyBtn = document.getElementById('cg-copy-key-btn');
  const cgDownloadKeyBtn = document.getElementById('cg-download-key-btn');
  const cgCopyCsrBtn = document.getElementById('cg-copy-csr-btn');
  const cgDownloadCsrBtn = document.getElementById('cg-download-csr-btn');
  const cgDownloadPfxBtn = document.getElementById('cg-download-pfx-btn');
  const cgCopyBundleBtn = document.getElementById('cg-copy-bundle-btn');
  const cgDownloadBundleBtn = document.getElementById('cg-download-bundle-btn');

  let currentCgMode = 'self-signed'; // 'self-signed' | 'csr'
  let currentKeySize = 2048;
  let generatedPfxBytes = null;
  let generatedDomainName = 'example.com';

  // Mode switching for Generator
  cgModeBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      cgModeBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentCgMode = btn.getAttribute('data-cg-mode');

      if (currentCgMode === 'csr') {
        if (cgValidityContainer) cgValidityContainer.style.display = 'none';
        if (cgPfxPassGroup) cgPfxPassGroup.style.display = 'none';
        if (cgGenerateBtnText) cgGenerateBtnText.textContent = 'Generate CSR & Private Key';
      } else {
        if (cgValidityContainer) cgValidityContainer.style.display = 'block';
        if (cgPfxPassGroup) cgPfxPassGroup.style.display = 'block';
        if (cgGenerateBtnText) cgGenerateBtnText.textContent = 'Generate SSL Certificate & Private Key';
      }
    });
  });

  // Key size switching
  cgKeysizeBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      cgKeysizeBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentKeySize = parseInt(btn.getAttribute('data-keysize'), 10) || 2048;
    });
  });

  // Subpane switching for Generator output
  cgTabBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      cgTabBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const targetPaneId = btn.getAttribute('data-cg-tab');
      cgSubpanes.forEach(pane => {
        pane.style.display = (pane.id === targetPaneId) ? 'block' : 'none';
      });
    });
  });

  // Generator Action
  if (cgGenerateBtn) {
    cgGenerateBtn.addEventListener('click', () => {
      const cn = (document.getElementById('cg-cn').value || '').trim();
      if (!cn) {
        alert('Please specify a Common Name / Primary Domain (e.g. example.com)');
        document.getElementById('cg-cn').focus();
        return;
      }

      generatedDomainName = cn.replace(/[^a-zA-Z0-9.-]/g, '_');
      const sansInput = (document.getElementById('cg-sans').value || '').trim();
      const org = (document.getElementById('cg-org').value || '').trim();
      const ou = (document.getElementById('cg-ou').value || '').trim();
      const locality = (document.getElementById('cg-locality').value || '').trim();
      const state = (document.getElementById('cg-state').value || '').trim();
      const country = (document.getElementById('cg-country').value || '').trim();
      const validityDays = parseInt(document.getElementById('cg-days').value, 10) || 365;
      const pfxPassword = document.getElementById('cg-pfx-password').value || '';

      // Button loading state
      const origText = cgGenerateBtn.innerHTML;
      cgGenerateBtn.disabled = true;
      cgGenerateBtn.innerHTML = `<span style="display:inline-flex;align-items:center;gap:8px;"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="spin-icon"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg> Generating ${currentKeySize}-bit RSA Keypair...</span>`;

      // Allow UI render before CPU heavy crypto
      setTimeout(() => {
        try {
          if (typeof forge === 'undefined') {
            throw new Error('Forge cryptographic engine is not loaded.');
          }

          // Build attributes
          const attrs = [{ name: 'commonName', value: cn }];
          if (country) attrs.push({ name: 'countryName', value: country });
          if (state) attrs.push({ name: 'stateOrProvinceName', value: state });
          if (locality) attrs.push({ name: 'localityName', value: locality });
          if (org) attrs.push({ name: 'organizationName', value: org });
          if (ou) attrs.push({ name: 'organizationalUnitName', value: ou });

          // Parse SANs
          const altNames = [];
          if (sansInput) {
            const rawSans = sansInput.split(',').map(s => s.trim()).filter(Boolean);
            rawSans.forEach(san => {
              // IP check (v4 / v6)
              if (/^(\d{1,3}\.){3}\d{1,3}$/.test(san) || san.includes(':')) {
                altNames.push({ type: 7, ip: san });
              } else {
                altNames.push({ type: 2, value: san });
              }
            });
          }
          // Ensure CN is in SAN if not already
          if (!altNames.some(a => a.value === cn || a.ip === cn)) {
            if (/^(\d{1,3}\.){3}\d{1,3}$/.test(cn) || cn.includes(':')) {
              altNames.unshift({ type: 7, ip: cn });
            } else {
              altNames.unshift({ type: 2, value: cn });
            }
          }

          // 1. Generate RSA Keypair
          const keys = forge.pki.rsa.generateKeyPair({ bits: currentKeySize, workers: -1 });
          const keyPem = forge.pki.privateKeyToPem(keys.privateKey);
          if (cgKeyOutput) cgKeyOutput.textContent = keyPem;

          if (currentCgMode === 'csr') {
            // Generate CSR
            const csr = forge.pki.createCertificationRequest();
            csr.publicKey = keys.publicKey;
            csr.setSubject(attrs);
            if (altNames.length > 0) {
              csr.setAttributes([{
                name: 'extensionRequest',
                extensions: [{
                  name: 'subjectAltName',
                  altNames: altNames
                }]
              }]);
            }
            csr.sign(keys.privateKey, forge.md.sha256.create());
            const csrPem = forge.pki.certificationRequestToPem(csr);
            if (cgCsrOutput) cgCsrOutput.textContent = csrPem;

            // UI view adjust for CSR
            if (cgNavCert) cgNavCert.style.display = 'none';
            if (cgNavCsr) cgNavCsr.style.display = 'inline-block';
            if (cgNavPfx) cgNavPfx.style.display = 'none';
            document.getElementById('cg-pane-csr').style.display = 'block';
            document.getElementById('cg-pane-cert').style.display = 'none';
            document.getElementById('cg-pane-key').style.display = 'none';
            document.getElementById('cg-pane-pfx').style.display = 'none';
            document.getElementById('cg-pane-bundle').style.display = 'none';

            cgTabBtns.forEach(b => b.classList.remove('active'));
            if (cgNavCsr) cgNavCsr.classList.add('active');
            if (cgStatusBadge) cgStatusBadge.textContent = 'CSR + KEY GENERATED';

          } else {
            // Generate Self-signed Certificate
            const cert = forge.pki.createCertificate();
            cert.publicKey = keys.publicKey;
            cert.serialNumber = '01' + forge.util.bytesToHex(forge.random.getBytesSync(8));
            cert.validity.notBefore = new Date();
            cert.validity.notAfter = new Date();
            cert.validity.notAfter.setDate(cert.validity.notBefore.getDate() + validityDays);

            cert.setSubject(attrs);
            cert.setIssuer(attrs);

            const extensions = [
              { name: 'basicConstraints', cA: true },
              { name: 'keyUsage', keyCertSign: true, digitalSignature: true, nonRepudiation: true, keyEncipherment: true, dataEncipherment: true },
              { name: 'extKeyUsage', serverAuth: true, clientAuth: true }
            ];
            if (altNames.length > 0) {
              extensions.push({ name: 'subjectAltName', altNames: altNames });
            }
            cert.setExtensions(extensions);

            cert.sign(keys.privateKey, forge.md.sha256.create());
            const certPem = forge.pki.certificateToPem(cert);
            if (cgCertOutput) cgCertOutput.textContent = certPem;
            if (cgBundleOutput) cgBundleOutput.textContent = `${certPem}\n${keyPem}`;

            // Generate PKCS#12 (PFX)
            const p12Asn1 = forge.pkcs12.toPkcs12Asn1(keys.privateKey, [cert], pfxPassword, {
              generateLocalKeyId: true,
              friendlyName: cn,
              algorithm: '3des'
            });
            const p12Der = forge.asn1.toDer(p12Asn1).getBytes();
            const p12U8 = new Uint8Array(p12Der.length);
            for (let i = 0; i < p12Der.length; i++) {
              p12U8[i] = p12Der.charCodeAt(i);
            }
            generatedPfxBytes = p12U8;

            if (cgPfxPassDisplay) {
              cgPfxPassDisplay.textContent = pfxPassword ? pfxPassword : '(No password set)';
            }

            // UI view adjust for Certificate
            if (cgNavCert) cgNavCert.style.display = 'inline-block';
            if (cgNavCsr) cgNavCsr.style.display = 'none';
            if (cgNavPfx) cgNavPfx.style.display = 'inline-block';
            document.getElementById('cg-pane-cert').style.display = 'block';
            document.getElementById('cg-pane-key').style.display = 'none';
            document.getElementById('cg-pane-csr').style.display = 'none';
            document.getElementById('cg-pane-pfx').style.display = 'none';
            document.getElementById('cg-pane-bundle').style.display = 'none';

            cgTabBtns.forEach(b => b.classList.remove('active'));
            if (cgNavCert) cgNavCert.classList.add('active');
            if (cgStatusBadge) cgStatusBadge.textContent = 'CERTIFICATE + KEY + PFX GENERATED';
          }

          if (cgResultsPanel) {
            cgResultsPanel.style.display = 'block';
            cgResultsPanel.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }

        } catch (err) {
          console.error(err);
          alert('Generation failed: ' + err.message);
        } finally {
          cgGenerateBtn.disabled = false;
          cgGenerateBtn.innerHTML = origText;
        }
      }, 50);
    });
  }

  // Clear Generator
  if (cgClearBtn) {
    cgClearBtn.addEventListener('click', () => {
      if (cgCertOutput) cgCertOutput.textContent = '';
      if (cgKeyOutput) cgKeyOutput.textContent = '';
      if (cgCsrOutput) cgCsrOutput.textContent = '';
      if (cgBundleOutput) cgBundleOutput.textContent = '';
      if (cgResultsPanel) cgResultsPanel.style.display = 'none';
      generatedPfxBytes = null;
    });
  }

  // Generator Copy / Download buttons
  if (cgCopyCertBtn) cgCopyCertBtn.addEventListener('click', () => copyWithFeedback(cgCopyCertBtn, cgCertOutput.textContent));
  if (cgDownloadCertBtn) cgDownloadCertBtn.addEventListener('click', () => downloadTextFile(cgCertOutput.textContent, `${generatedDomainName}.crt`));

  if (cgCopyKeyBtn) cgCopyKeyBtn.addEventListener('click', () => copyWithFeedback(cgCopyKeyBtn, cgKeyOutput.textContent));
  if (cgDownloadKeyBtn) cgDownloadKeyBtn.addEventListener('click', () => downloadTextFile(cgKeyOutput.textContent, `${generatedDomainName}.key`));

  if (cgCopyCsrBtn) cgCopyCsrBtn.addEventListener('click', () => copyWithFeedback(cgCopyCsrBtn, cgCsrOutput.textContent));
  if (cgDownloadCsrBtn) cgDownloadCsrBtn.addEventListener('click', () => downloadTextFile(cgCsrOutput.textContent, `${generatedDomainName}.csr`));

  if (cgCopyBundleBtn) cgCopyBundleBtn.addEventListener('click', () => copyWithFeedback(cgCopyBundleBtn, cgBundleOutput.textContent));
  if (cgDownloadBundleBtn) cgDownloadBundleBtn.addEventListener('click', () => downloadTextFile(cgBundleOutput.textContent, `${generatedDomainName}-bundle.pem`));

  if (cgDownloadPfxBtn) {
    cgDownloadPfxBtn.addEventListener('click', () => {
      if (!generatedPfxBytes) {
        alert('No PFX bundle available. Please generate certificate first.');
        return;
      }
      const blob = new Blob([generatedPfxBytes], { type: 'application/x-pkcs12' });
      downloadBlob(blob, `${generatedDomainName}.pfx`);
    });
  }


  // ============================================================
  // ─── TAB: CER ⇋ PFX CONVERTER LOGIC ─────────────────────────
  // ============================================================
  const convModeBtns = document.querySelectorAll('#conv-mode-group .tool-pill-btn');
  const convPanelCerToPfx = document.getElementById('conv-panel-cer-to-pfx');
  const convPanelPfxToCer = document.getElementById('conv-panel-pfx-to-cer');

  // CER -> PFX Elements
  const convDropCert = document.getElementById('conv-drop-cert');
  const convFileCert = document.getElementById('conv-file-cert');
  const convBadgeCert = document.getElementById('conv-badge-cert');
  const convTextCert = document.getElementById('conv-text-cert');

  const convDropKey = document.getElementById('conv-drop-key');
  const convFileKey = document.getElementById('conv-file-key');
  const convBadgeKey = document.getElementById('conv-badge-key');
  const convTextKey = document.getElementById('conv-text-key');

  const convTextCa = document.getElementById('conv-text-ca');
  const convPfxOutPassword = document.getElementById('conv-pfx-out-password');
  const convPfxFriendlyName = document.getElementById('conv-pfx-friendly-name');
  const convConvertToPfxBtn = document.getElementById('conv-convert-to-pfx-btn');

  // PFX -> CER Elements
  const convDropPfx = document.getElementById('conv-drop-pfx');
  const convFilePfx = document.getElementById('conv-file-pfx');
  const convBadgePfx = document.getElementById('conv-badge-pfx');
  const convPfxInPassword = document.getElementById('conv-pfx-in-password');
  const convExtractPfxBtn = document.getElementById('conv-extract-pfx-btn');

  const convExtractResultsPanel = document.getElementById('conv-extract-results-panel');
  const convExtCertOutput = document.getElementById('conv-ext-cert-output');
  const convExtKeyOutput = document.getElementById('conv-ext-key-output');
  const convExtCaOutput = document.getElementById('conv-ext-ca-output');
  const convExtCaGroup = document.getElementById('conv-ext-ca-group');

  const convCopyExtCertBtn = document.getElementById('conv-copy-ext-cert-btn');
  const convDownloadExtCertBtn = document.getElementById('conv-download-ext-cert-btn');
  const convCopyExtKeyBtn = document.getElementById('conv-copy-ext-key-btn');
  const convDownloadExtKeyBtn = document.getElementById('conv-download-ext-key-btn');
  const convCopyExtCaBtn = document.getElementById('conv-copy-ext-ca-btn');
  const convDownloadExtCaBtn = document.getElementById('conv-download-ext-ca-btn');

  let uploadedPfxArrayBuffer = null;

  // Conversion Mode Toggle
  convModeBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      convModeBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const mode = btn.getAttribute('data-conv-mode');

      if (mode === 'cer-to-pfx') {
        convPanelCerToPfx.style.display = 'block';
        convPanelPfxToCer.style.display = 'none';
        if (convExtractResultsPanel) convExtractResultsPanel.style.display = 'none';
      } else {
        convPanelCerToPfx.style.display = 'none';
        convPanelPfxToCer.style.display = 'block';
      }
    });
  });

  // Helper for File Drag & Drop
  function setupDropZone(dropZone, fileInput, onFileLoaded, isBinary = false) {
    if (!dropZone || !fileInput) return;

    dropZone.addEventListener('click', () => fileInput.click());

    ['dragenter', 'dragover'].forEach(eventName => {
      dropZone.addEventListener(eventName, (e) => {
        e.preventDefault();
        e.stopPropagation();
        dropZone.classList.add('dragover');
      });
    });

    ['dragleave', 'drop'].forEach(eventName => {
      dropZone.addEventListener(eventName, (e) => {
        e.preventDefault();
        e.stopPropagation();
        dropZone.classList.remove('dragover');
      });
    });

    dropZone.addEventListener('drop', (e) => {
      const dt = e.dataTransfer;
      if (dt.files && dt.files.length > 0) {
        handleFile(dt.files[0]);
      }
    });

    fileInput.addEventListener('change', (e) => {
      if (e.target.files && e.target.files.length > 0) {
        handleFile(e.target.files[0]);
      }
    });

    function handleFile(file) {
      const reader = new FileReader();
      if (isBinary) {
        reader.onload = (ev) => onFileLoaded(ev.target.result, file.name);
        reader.readAsArrayBuffer(file);
      } else {
        reader.onload = (ev) => onFileLoaded(ev.target.result, file.name);
        reader.readAsText(file);
      }
    }
  }

  // Set up Dropzones
  setupDropZone(convDropCert, convFileCert, (content, name) => {
    if (convTextCert) convTextCert.value = content;
    if (convBadgeCert) {
      convBadgeCert.textContent = `✓ ${name}`;
      convBadgeCert.style.display = 'inline-flex';
    }
  });

  setupDropZone(convDropKey, convFileKey, (content, name) => {
    if (convTextKey) convTextKey.value = content;
    if (convBadgeKey) {
      convBadgeKey.textContent = `✓ ${name}`;
      convBadgeKey.style.display = 'inline-flex';
    }
  });

  setupDropZone(convDropPfx, convFilePfx, (content, name) => {
    uploadedPfxArrayBuffer = content;
    if (convBadgePfx) {
      convBadgePfx.textContent = `✓ Loaded ${name} (${(content.byteLength / 1024).toFixed(1)} KB)`;
      convBadgePfx.style.display = 'inline-flex';
    }
  }, true);


  // 1. EXECUTE: CER + KEY ➔ PFX
  if (convConvertToPfxBtn) {
    convConvertToPfxBtn.addEventListener('click', () => {
      const certRaw = (convTextCert ? convTextCert.value : '').trim();
      const keyRaw = (convTextKey ? convTextKey.value : '').trim();
      const caRaw = (convTextCa ? convTextCa.value : '').trim();
      const pfxPass = (convPfxOutPassword ? convPfxOutPassword.value : '');
      const friendlyName = (convPfxFriendlyName ? convPfxFriendlyName.value : '') || 'certificate';

      if (!certRaw) {
        alert('Please provide your Certificate (.cer / .crt / PEM).');
        if (convTextCert) convTextCert.focus();
        return;
      }
      if (!keyRaw) {
        alert('Please provide your Private Key (.key / PEM).');
        if (convTextKey) convTextKey.focus();
        return;
      }

      try {
        if (typeof forge === 'undefined') {
          throw new Error('Cryptographic engine not loaded.');
        }

        // Parse Primary Certificate
        let certObj;
        try {
          certObj = forge.pki.certificateFromPem(certRaw);
        } catch (e) {
          throw new Error('Failed to parse Certificate. Please ensure it is a valid PEM format starting with -----BEGIN CERTIFICATE-----');
        }

        // Parse Private Key (Support PKCS#1 and PKCS#8)
        let keyObj;
        try {
          keyObj = forge.pki.privateKeyFromPem(keyRaw);
        } catch (e) {
          throw new Error('Failed to parse Private Key. Please ensure it is a valid unencrypted RSA/PKCS#8 PEM private key.');
        }

        // Parse optional CA chain
        const certChain = [certObj];
        if (caRaw) {
          const caMatches = caRaw.match(/-----BEGIN CERTIFICATE-----[\s\S]+?-----END CERTIFICATE-----/g);
          if (caMatches && caMatches.length > 0) {
            caMatches.forEach(caPem => {
              try {
                const caCert = forge.pki.certificateFromPem(caPem);
                certChain.push(caCert);
              } catch (err) {
                console.warn('Skipping invalid CA cert in chain', err);
              }
            });
          }
        }

        // Create PKCS#12 Asn1
        const p12Asn1 = forge.pkcs12.toPkcs12Asn1(keyObj, certChain, pfxPass, {
          generateLocalKeyId: true,
          friendlyName: friendlyName,
          algorithm: '3des'
        });

        const p12Der = forge.asn1.toDer(p12Asn1).getBytes();
        const p12U8 = new Uint8Array(p12Der.length);
        for (let i = 0; i < p12Der.length; i++) {
          p12U8[i] = p12Der.charCodeAt(i);
        }

        const blob = new Blob([p12U8], { type: 'application/x-pkcs12' });
        downloadBlob(blob, `${friendlyName.replace(/[^a-zA-Z0-9.-]/g, '_')}.pfx`);

      } catch (err) {
        console.error(err);
        alert(err.message || 'Conversion failed.');
      }
    });
  }


  // 2. EXECUTE: PFX ➔ CER + KEY (EXTRACT)
  if (convExtractPfxBtn) {
    convExtractPfxBtn.addEventListener('click', () => {
      if (!uploadedPfxArrayBuffer) {
        alert('Please upload or drag & drop a .pfx or .p12 file first.');
        return;
      }

      const pfxPassword = convPfxInPassword ? convPfxInPassword.value : '';

      try {
        if (typeof forge === 'undefined') {
          throw new Error('Cryptographic engine not loaded.');
        }

        // Convert ArrayBuffer to binary string
        const u8 = new Uint8Array(uploadedPfxArrayBuffer);
        let binaryStr = '';
        for (let i = 0; i < u8.length; i++) {
          binaryStr += String.fromCharCode(u8[i]);
        }

        const p12Asn1 = forge.asn1.fromDer(binaryStr);
        let p12Obj;
        try {
          p12Obj = forge.pkcs12.pkcs12FromAsn1(p12Asn1, pfxPassword);
        } catch (e) {
          throw new Error('Failed to decrypt PFX archive. Please verify if the password is correct.');
        }

        let mainCertPem = '';
        let privateKeyPem = '';
        const caPems = [];

        // Traverse safe contents & safe bags
        for (let sci = 0; sci < p12Obj.safeContents.length; sci++) {
          const sc = p12Obj.safeContents[sci];
          for (let sbi = 0; sbi < sc.safeBags.length; sbi++) {
            const bag = sc.safeBags[sbi];
            if (bag.type === forge.pki.oids.certBag) {
              if (bag.cert) {
                const cPem = forge.pki.certificateToPem(bag.cert);
                if (!mainCertPem) {
                  mainCertPem = cPem;
                } else {
                  caPems.push(cPem);
                }
              }
            } else if (bag.type === forge.pki.oids.pkcs8ShroudedKeyBag || bag.type === forge.pki.oids.keyBag) {
              if (bag.key) {
                privateKeyPem = forge.pki.privateKeyToPem(bag.key);
              }
            }
          }
        }

        if (!mainCertPem && !privateKeyPem) {
          throw new Error('No certificates or private keys could be extracted from this PFX file.');
        }

        if (convExtCertOutput) convExtCertOutput.textContent = mainCertPem || '(No Certificate found in PFX)';
        if (convExtKeyOutput) convExtKeyOutput.textContent = privateKeyPem || '(No Private Key found in PFX)';

        if (caPems.length > 0 && convExtCaOutput && convExtCaGroup) {
          convExtCaOutput.textContent = caPems.join('\n');
          convExtCaGroup.style.display = 'block';
        } else if (convExtCaGroup) {
          convExtCaGroup.style.display = 'none';
        }

        if (convExtractResultsPanel) {
          convExtractResultsPanel.style.display = 'block';
          convExtractResultsPanel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }

      } catch (err) {
        console.error(err);
        alert(err.message || 'PFX Extraction failed.');
      }
    });
  }

  // Extraction Copy & Download Buttons
  if (convCopyExtCertBtn) convCopyExtCertBtn.addEventListener('click', () => copyWithFeedback(convCopyExtCertBtn, convExtCertOutput.textContent));
  if (convDownloadExtCertBtn) convDownloadExtCertBtn.addEventListener('click', () => downloadTextFile(convExtCertOutput.textContent, 'extracted-certificate.crt'));

  if (convCopyExtKeyBtn) convCopyExtKeyBtn.addEventListener('click', () => copyWithFeedback(convCopyExtKeyBtn, convExtKeyOutput.textContent));
  if (convDownloadExtKeyBtn) convDownloadExtKeyBtn.addEventListener('click', () => downloadTextFile(convExtKeyOutput.textContent, 'extracted-private.key'));

  if (convCopyExtCaBtn) convCopyExtCaBtn.addEventListener('click', () => copyWithFeedback(convCopyExtCaBtn, convExtCaOutput.textContent));
  if (convDownloadExtCaBtn) convDownloadExtCaBtn.addEventListener('click', () => downloadTextFile(convExtCaOutput.textContent, 'extracted-ca-bundle.crt'));
});


