/**
 * Tests for Home page component.
 */
import React from 'react';
import { render, screen, waitFor, act } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import Home from '../pages/Home';

// Mock the API module
jest.mock('../api', () => ({
  getAggregateMetrics: jest.fn(),
  getProjects: jest.fn(),
  getLatestProjectStatuses: jest.fn(),
  getSitesForMap: jest.fn(),
  getPriorityScores: jest.fn(),
  getInvestigationList: jest.fn(),
  getChargers: jest.fn(),
}));

import { 
  getAggregateMetrics, 
  getProjects, 
  getLatestProjectStatuses, 
  getSitesForMap,
  getPriorityScores,
  getInvestigationList,
  getChargers,
} from '../api';

jest.mock('react-router-dom', () => {
  const React = require('react');
  const searchParams = new URLSearchParams();
  const setSearchParams = jest.fn();
  return {
    BrowserRouter: ({ children }) => React.createElement('div', null, children),
    Link: ({ children, to, ...props }) => React.createElement('a', { href: to, ...props }, children),
    useSearchParams: () => [searchParams, setSearchParams],
  };
});

jest.mock('../components/MapView', () => {
  const React = require('react');
  return () => React.createElement('div', { 'data-testid': 'map-container' });
});

const renderWithRouter = (ui) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>);
};

describe('Home Page', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    getAggregateMetrics.mockResolvedValue({ 
      data: { 
        data: [],
        total_sites: 0,
        total_chargers: 0,
      } 
    });
    getProjects.mockResolvedValue({ data: [] });
    getLatestProjectStatuses.mockResolvedValue({ data: [] });
    getSitesForMap.mockResolvedValue({ data: [] });
    getPriorityScores.mockResolvedValue({ data: { items: [] } });
    getInvestigationList.mockResolvedValue({ data: { items: [] } });
    getChargers.mockResolvedValue({ data: [] });
  });

  test('renders page header', async () => {
    await act(async () => {
      renderWithRouter(<Home />);
    });
    
    await waitFor(() => {
      expect(screen.getByText(/EV Infrastructure/i)).toBeInTheDocument();
    });
  });

  test('renders map container', async () => {
    await act(async () => {
      renderWithRouter(<Home />);
    });
    
    await waitFor(() => {
      expect(screen.getByTestId('map-container')).toBeInTheDocument();
    });
  });

  test('calls API functions on mount', async () => {
    await act(async () => {
      renderWithRouter(<Home />);
    });
    
    await waitFor(() => {
      expect(getProjects).toHaveBeenCalled();
    });
  });
});
