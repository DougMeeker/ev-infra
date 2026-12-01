import { render, screen } from '@testing-library/react';
import App from './App';
import { AuthProvider } from './AuthProvider';

jest.mock('./components/Header', () => {
  const React = require('react');
  return () => React.createElement('header');
});

jest.mock('./pages/Home', () => {
  const React = require('react');
  return () => React.createElement('h1', null, 'EV Infrastructure Sites');
});

test('renders the application route container', () => {
  render(<AuthProvider><App /></AuthProvider>);
  expect(screen.getByTestId('routes')).toBeInTheDocument();
});
