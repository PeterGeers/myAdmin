import React from 'react';
import ReactDOM from 'react-dom/client';
import './index.css';
import { Amplify } from 'aws-amplify';
import { HelmetProvider } from 'react-helmet-async';
import App from './App';
import awsconfig from './aws-exports';
import { applySharedDeviceStorage } from './config/sharedDevice';
import './i18n'; // Initialize i18n

// Configure AWS Amplify
Amplify.configure(awsconfig);

// Shared-device mode (task 4.1 / REQ6.1): if this tab opted in, store Cognito
// tokens in sessionStorage so they die when the tab closes. Must run before auth
// rehydrates.
applySharedDeviceStorage();

const root = ReactDOM.createRoot(
  document.getElementById('root') as HTMLElement
);
root.render(
  <React.StrictMode>
    <HelmetProvider>
      <App />
    </HelmetProvider>
  </React.StrictMode>
);

