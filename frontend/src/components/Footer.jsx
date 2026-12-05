import React from 'react';
import { Link } from 'react-router-dom';
import '../styles/Footer.css';

const REPO_URL = 'https://github.com/Praso28/StegnoX';

const Footer = () => {
  return (
    <footer className="footer">
      <div className="footer-content">
        <div className="footer-section">
          <h3>StegnoX</h3>
          <p>Steganography and CTF toolkit</p>
        </div>

        <div className="footer-section">
          <h3>Links</h3>
          <ul>
            <li><Link to="/">Home</Link></li>
            <li><Link to="/tools">CTF Tools</Link></li>
            <li><a href={`${REPO_URL}#api`} target="_blank" rel="noreferrer">API docs</a></li>
          </ul>
        </div>

        <div className="footer-section">
          <h3>Source</h3>
          <p><a href={REPO_URL} target="_blank" rel="noreferrer">github.com/Praso28/StegnoX</a></p>
          <p><a href={`${REPO_URL}/issues`} target="_blank" rel="noreferrer">Report an issue</a></p>
        </div>
      </div>

      <div className="footer-bottom">
        <p>&copy; {new Date().getFullYear()} StegnoX · MIT License</p>
      </div>
    </footer>
  );
};

export default Footer;
