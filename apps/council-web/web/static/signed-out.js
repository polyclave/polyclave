// Signed out, or refused: say which.
'use strict';
document.addEventListener('DOMContentLoaded', () => {
  const reason = new URLSearchParams(location.search).get('reason');
  if (reason === 'denied') {
    document.getElementById('title').textContent = 'You do not have access to the council';
    document.getElementById('text').textContent = 'Your account signed in, but it is not in the workspace-users group. Ask a Polyclave administrator to add you.';
  } else if (reason === 'failed') {
    document.getElementById('title').textContent = 'Sign-in did not finish';
    document.getElementById('text').textContent = 'The sign-in expired or was interrupted. Try again.';
  }
});
