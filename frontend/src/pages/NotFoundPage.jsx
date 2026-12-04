import React from 'react';
import { Link } from 'react-router-dom';

const NotFoundPage = () => (
  <div className="not-found-page">
    <h1>404</h1>
    <p>This page does not exist.</p>
    <Link to="/" className="primary-button">Back to home</Link>
  </div>
);

export default NotFoundPage;
