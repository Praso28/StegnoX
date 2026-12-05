import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import FileUpload from '../components/FileUpload';
import {
  bitPlane,
  fixPng,
  getOperations,
  runCipher,
  runDecoder,
  runMagic,
  stegoScan
} from '../services/ctfService';

const KEY_OPS = ['vigenere_decrypt', 'vigenere_encrypt', 'xor_with_key'];
const BYTE_OPS = ['xor_with_key', 'xor_bruteforce', 'xor_repeating_crack', 'xor_known_plaintext'];

const downloadBlob = (blob, name) => {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

const Flags = ({ flags }) =>
  flags && flags.length > 0 ? (
    <div className="ctf-flags">
      {flags.map((f) => (
        <code key={f} className="ctf-flag">{f}</code>
      ))}
    </div>
  ) : null;

const Candidate = ({ item, title }) => (
  <div className="ctf-candidate">
    <div className="ctf-candidate-head">
      <strong>{title}</strong>
      {item.file_type && <span className="ctf-badge">{item.file_type}</span>}
      {typeof item.score === 'number' && <span className="ctf-score">score {item.score}</span>}
    </div>
    <Flags flags={item.flags} />
    <pre className="ctf-output">{item.text}</pre>
  </div>
);

const ResultList = ({ result }) => {
  if (!result) return null;
  if (Array.isArray(result)) {
    if (result.length === 0) return <p className="no-results">Nothing useful found.</p>;
    return result.map((item, i) => (
      <Candidate key={i} item={item} title={item.path ? item.path.join(' → ') : item.label} />
    ));
  }
  return <Candidate item={result} title="Result" />;
};

/* ---------------- Decode tab ---------------- */
const DecodeTab = ({ decoders, flagFormat }) => {
  const [input, setInput] = useState('');
  const [decoder, setDecoder] = useState('magic');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setError('');
    setResult(null);
    try {
      setResult(decoder === 'magic'
        ? await runMagic(input, flagFormat)
        : await runDecoder(input, decoder, flagFormat));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="option-group">
        <label className="option-label" htmlFor="decoder">Decoder</label>
        <select id="decoder" className="option-select" value={decoder} onChange={(e) => setDecoder(e.target.value)}>
          <option value="magic">Magic (try chains automatically)</option>
          {decoders.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
      </div>
      <textarea className="message-input" rows={6} value={input} placeholder="Paste encoded text..."
        onChange={(e) => setInput(e.target.value)} />
      <button className="analyze-button" disabled={!input || busy} onClick={run}>
        {busy ? 'Working...' : 'Decode'}
      </button>
      {error && <div className="error-message">{error}</div>}
      <div className="ctf-results"><ResultList result={result} /></div>
    </div>
  );
};

/* ---------------- Cipher tab ---------------- */
const CipherTab = ({ operations, flagFormat }) => {
  const names = Object.keys(operations);
  const [op, setOp] = useState('caesar_bruteforce');
  const [input, setInput] = useState('');
  const [key, setKey] = useState('');
  const [known, setKnown] = useState('flag{');
  const [inputFormat, setInputFormat] = useState('text');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setError('');
    setResult(null);
    try {
      const payload = { operation: op, input, flag_format: flagFormat || undefined };
      if (KEY_OPS.includes(op)) payload.key = key;
      if (op === 'xor_known_plaintext') payload.known = known;
      if (BYTE_OPS.includes(op)) payload.input_format = inputFormat;
      setResult(await runCipher(payload));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="ctf-row">
        <div className="option-group">
          <label className="option-label" htmlFor="op">Operation</label>
          <select id="op" className="option-select" value={op} onChange={(e) => { setOp(e.target.value); setResult(null); }}>
            {names.map((n) => <option key={n} value={n}>{operations[n]}</option>)}
          </select>
        </div>
        {BYTE_OPS.includes(op) && (
          <div className="option-group">
            <label className="option-label" htmlFor="fmt">Input is</label>
            <select id="fmt" className="option-select" value={inputFormat} onChange={(e) => setInputFormat(e.target.value)}>
              <option value="hex">hex</option>
              <option value="base64">base64</option>
              <option value="text">text</option>
            </select>
          </div>
        )}
        {KEY_OPS.includes(op) && (
          <div className="option-group">
            <label className="option-label" htmlFor="key">Key</label>
            <input id="key" value={key} onChange={(e) => setKey(e.target.value)} />
          </div>
        )}
        {op === 'xor_known_plaintext' && (
          <div className="option-group">
            <label className="option-label" htmlFor="known">Known plaintext prefix</label>
            <input id="known" value={known} onChange={(e) => setKnown(e.target.value)} />
          </div>
        )}
      </div>
      <textarea className="message-input" rows={6} value={input} placeholder="Ciphertext..."
        onChange={(e) => setInput(e.target.value)} />
      <button className="analyze-button" disabled={!input || busy} onClick={run}>
        {busy ? 'Working...' : 'Run'}
      </button>
      {error && <div className="error-message">{error}</div>}
      <div className="ctf-results"><ResultList result={result} /></div>
    </div>
  );
};

/* ---------------- Image tab ---------------- */
const ImageTab = ({ flagFormat }) => {
  const { isAuthenticated } = useAuth();
  const [file, setFile] = useState(null);
  const [scan, setScan] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [channel, setChannel] = useState('r');
  const [bit, setBit] = useState(0);
  const [planeUrl, setPlaneUrl] = useState(null);

  useEffect(() => () => planeUrl && URL.revokeObjectURL(planeUrl), [planeUrl]);

  if (!isAuthenticated) {
    return (
      <p>
        Image tools need an account so uploads stay private. <Link to="/login">Log in</Link> or{' '}
        <Link to="/register">register</Link>.
      </p>
    );
  }

  const runScan = async () => {
    setBusy(true);
    setError('');
    setScan(null);
    try {
      setScan(await stegoScan(file, flagFormat));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const showPlane = async () => {
    setError('');
    try {
      const blob = await bitPlane(file, channel, bit);
      setPlaneUrl(URL.createObjectURL(blob));
    } catch (e) {
      setError(e.message);
    }
  };

  const doFix = async (width, height) => {
    try {
      downloadBlob(await fixPng(file, width, height), `fixed_${file.name}`);
    } catch (e) {
      setError(e.message);
    }
  };

  const ihdr = scan?.png_chunks?.ihdr_fix;

  return (
    <div>
      <FileUpload onFileSelect={(f) => { setFile(f); setScan(null); setPlaneUrl(null); }} />
      <button className="analyze-button" disabled={!file || busy} onClick={runScan}>
        {busy ? 'Scanning...' : 'Run all image checks'}
      </button>
      {error && <div className="error-message">{error}</div>}

      {file && (
        <div className="ctf-section">
          <h3>Bit plane viewer</h3>
          <div className="ctf-row">
            <select className="option-select" value={channel} onChange={(e) => setChannel(e.target.value)}>
              {['r', 'g', 'b', 'a', 'gray'].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <select className="option-select" value={bit} onChange={(e) => setBit(Number(e.target.value))}>
              {[0, 1, 2, 3, 4, 5, 6, 7].map((b) => <option key={b} value={b}>bit {b}</option>)}
            </select>
            <button onClick={showPlane}>Show</button>
          </div>
          {planeUrl && <img className="encoded-image ctf-plane" src={planeUrl} alt={`${channel} bit ${bit}`} />}
        </div>
      )}

      {scan && (
        <div className="ctf-results">
          <div className="ctf-section">
            <h3>Flags</h3>
            {scan.flags.length ? <Flags flags={scan.flags} /> : <p>No flag found with the usual prefixes.</p>}
            {scan.possible_flags?.length > 0 && (
              <details>
                <summary>Other {'{…}'} matches ({scan.possible_flags.length})</summary>
                <Flags flags={scan.possible_flags} />
              </details>
            )}
          </div>

          {ihdr && (
            <div className="ctf-section security-note">
              <h3>PNG size was changed</h3>
              {ihdr.correct ? (
                <>
                  <p>The header CRC matches {ihdr.correct[0]}×{ihdr.correct[1]}, not {ihdr.original[0]}×{ihdr.original[1]}. Part of the image is hidden.</p>
                  <button onClick={() => doFix(ihdr.correct[0], ihdr.correct[1])}>Download fixed PNG</button>
                </>
              ) : (
                <p>The IHDR CRC is wrong but no width or height up to 8192 matches it.</p>
              )}
            </div>
          )}

          <div className="ctf-section">
            <h3>LSB sweep</h3>
            {Array.isArray(scan.lsb_scan) && scan.lsb_scan.length ? scan.lsb_scan.map((h) => (
              <Candidate key={h.config} title={h.config} item={{ ...h, text: h.text || h.preview }} />
            )) : <p>No readable data in the common bit orders.</p>}
          </div>

          <div className="ctf-section">
            <h3>Data after the end of the image</h3>
            {scan.trailing_data?.found ? (
              <Candidate title={`${scan.trailing_data.length} bytes at offset ${scan.trailing_data.offset}`}
                item={{ ...scan.trailing_data, text: scan.trailing_data.preview }} />
            ) : <p>None.</p>}
          </div>

          <div className="ctf-section">
            <h3>Embedded file signatures</h3>
            {Array.isArray(scan.embedded_files) && scan.embedded_files.length ? (
              <ul>{scan.embedded_files.map((e) => <li key={e.offset}>{e.file_type} at offset {e.offset}</li>)}</ul>
            ) : <p>None.</p>}
          </div>

          {scan.png_chunks?.is_png && (
            <div className="ctf-section">
              <h3>PNG chunks</h3>
              <table className="metadata-table">
                <tbody>
                  {scan.png_chunks.chunks.map((c, i) => (
                    <tr key={i}>
                      <td className="key">{c.type}</td>
                      <td>{c.length} bytes{c.crc_ok === false ? ' · CRC mismatch' : ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {scan.png_chunks.text_chunks && (
                <pre className="ctf-output">{JSON.stringify(scan.png_chunks.text_chunks, null, 2)}</pre>
              )}
            </div>
          )}

          <div className="ctf-section">
            <h3>Strings ({scan.strings?.count ?? 0})</h3>
            <pre className="ctf-output">{(scan.strings?.strings || []).join('\n')}</pre>
          </div>
        </div>
      )}
    </div>
  );
};

/* ---------------- Page ---------------- */
const TABS = [
  { id: 'decode', label: 'Decode' },
  { id: 'cipher', label: 'Ciphers & XOR' },
  { id: 'image', label: 'Image forensics' }
];

const CtfToolsPage = () => {
  const [tab, setTab] = useState('decode');
  const [ops, setOps] = useState({ ciphers: {}, decoders: [] });
  const [flagFormat, setFlagFormat] = useState('');

  useEffect(() => {
    getOperations().then(setOps).catch(() => {});
  }, []);

  return (
    <div className="analyze-page ctf-page">
      <div className="page-header">
        <h1>CTF Tools</h1>
        <p>Decode chains, break classical ciphers and XOR, and run zsteg-style image checks.</p>
      </div>

      <div className="analyze-container ctf-container">
        <div className="ctf-top">
          <div className="results-tabs">
            {TABS.map((t) => (
              <button key={t.id} className={tab === t.id ? 'active' : ''} onClick={() => setTab(t.id)}>
                {t.label}
              </button>
            ))}
          </div>
          <div className="option-group ctf-flag-format">
            <label className="option-label" htmlFor="flagfmt">Flag format (regex, optional)</label>
            <input id="flagfmt" value={flagFormat} placeholder="e.g. picoCTF\{[^}]+\}"
              onChange={(e) => setFlagFormat(e.target.value)} />
          </div>
        </div>

        {tab === 'decode' && <DecodeTab decoders={ops.decoders} flagFormat={flagFormat} />}
        {tab === 'cipher' && <CipherTab operations={ops.ciphers} flagFormat={flagFormat} />}
        {tab === 'image' && <ImageTab flagFormat={flagFormat} />}
      </div>
    </div>
  );
};

export default CtfToolsPage;
