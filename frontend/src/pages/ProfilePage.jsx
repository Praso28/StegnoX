import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const formatDate = (value) => (value ? new Date(value).toLocaleString() : 'Never');

const ProfilePage = () => {
  const { currentUser, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate('/');
  };

  if (!currentUser) {
    return <div className="loading-message">Loading profile...</div>;
  }

  return (
    <div className="profile-page">
      <div className="page-header">
        <h1>Profile</h1>
        <p>Your StegnoX account</p>
      </div>

      <div className="profile-card">
        <div className="metadata-item">
          <span className="metadata-label">Username</span>
          <span className="metadata-value">{currentUser.username}</span>
        </div>
        <div className="metadata-item">
          <span className="metadata-label">Email</span>
          <span className="metadata-value">{currentUser.email}</span>
        </div>
        <div className="metadata-item">
          <span className="metadata-label">Role</span>
          <span className="metadata-value">{currentUser.role}</span>
        </div>
        <div className="metadata-item">
          <span className="metadata-label">Member since</span>
          <span className="metadata-value">{formatDate(currentUser.created_at)}</span>
        </div>
        <div className="metadata-item">
          <span className="metadata-label">Last login</span>
          <span className="metadata-value">{formatDate(currentUser.last_login)}</span>
        </div>

        <button className="logout-button" onClick={handleLogout}>
          Log out
        </button>
      </div>
    </div>
  );
};

export default ProfilePage;
