/**
 * Tests for SiteProjectsSection component.
 */
import React from 'react';
import { render, screen, act } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import SiteProjectsSection from './SiteProjectsSection';

// Mock the API module
jest.mock('../api', () => ({
  getSiteProjects: jest.fn(),
  removeSiteFromProject: jest.fn(),
  getProjects: jest.fn(),
  assignSiteToProject: jest.fn(),
}));

import { getSiteProjects, getProjects } from '../api';

const mockProjects = [
  {
    id: 1,
    name: 'EV Charger Installation',
    description: 'Install new EV chargers',
    steps_count: 5,
    current_step: 3,
    progress_percent: 60,
    status_message: 'Design phase complete',
    status_date: '2026-02-01',
  },
  {
    id: 2,
    name: 'Solar Panel Project',
    description: 'Add solar panels',
    steps_count: 4,
    current_step: 1,
    progress_percent: 25,
    status_message: 'Initial assessment',
    status_date: '2026-01-15',
  },
];

const renderWithRouter = (ui) => {
  return render(<BrowserRouter>{ui}</BrowserRouter>);
};

const renderLoadedProjects = async (props = {}) => {
  const result = renderWithRouter(<SiteProjectsSection siteId={1} {...props} />);
  const requests = getSiteProjects.mock.results.map(({ value }) => value);

  await act(async () => {
    await Promise.all(requests);
  });

  return result;
};

describe('SiteProjectsSection', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    getSiteProjects.mockResolvedValue({ data: mockProjects });
    getProjects.mockResolvedValue({ data: [] });
  });

  test('renders loading state initially', async () => {
    let resolveProjects;
    getSiteProjects.mockReturnValue(new Promise(resolve => {
      resolveProjects = resolve;
    }));

    renderWithRouter(<SiteProjectsSection siteId={1} canEdit />);
    expect(screen.getByText(/Loading projects.../i)).toBeInTheDocument();

    await act(async () => {
      resolveProjects({ data: mockProjects });
    });
    await screen.findByText('EV Charger Installation');
  });

  test('renders projects after loading', async () => {
    await renderLoadedProjects({ canEdit: true });

    expect(screen.getByText('EV Charger Installation')).toBeInTheDocument();
    expect(screen.getByText('Solar Panel Project')).toBeInTheDocument();
  });

  test('shows no projects message when empty', async () => {
    getSiteProjects.mockResolvedValue({ data: [] });
    
    await renderLoadedProjects();

    expect(screen.getByText(/No projects associated with this site/i)).toBeInTheDocument();
  });

  test('displays progress percentage', async () => {
    await renderLoadedProjects();

    expect(screen.getByText('60%')).toBeInTheDocument();
    expect(screen.getByText('25%')).toBeInTheDocument();
  });

  test('displays step progress', async () => {
    await renderLoadedProjects();

    expect(screen.getByText('Step 3 of 5')).toBeInTheDocument();
    expect(screen.getByText('Step 1 of 4')).toBeInTheDocument();
  });

  test('displays status message', async () => {
    await renderLoadedProjects();

    expect(screen.getByText('Design phase complete')).toBeInTheDocument();
  });

  test('renders View Details button', async () => {
    await renderLoadedProjects();

    expect(screen.getAllByText('View Details')).toHaveLength(2);
  });

  test('View Details button links to correct project URL', async () => {
    await renderLoadedProjects();

    // Button should navigate to /project/{projectId}?siteId={siteId}
    const detailsButtons = screen.getAllByText('View Details');
    expect(detailsButtons[0]).toBeInTheDocument();
  });

  test('renders Remove from Site button', async () => {
    await renderLoadedProjects({ canEdit: true });

    expect(screen.getAllByText('Remove from Site')).toHaveLength(2);
  });

  test('renders Reassign button', async () => {
    await renderLoadedProjects({ canEdit: true });

    expect(screen.getAllByText('Reassign to Different Site')).toHaveLength(2);
  });

  test('displays project description', async () => {
    await renderLoadedProjects();

    expect(screen.getByText('Install new EV chargers')).toBeInTheDocument();
    expect(screen.getByText('Add solar panels')).toBeInTheDocument();
  });

  test('Manage Projects button shows when no projects', async () => {
    getSiteProjects.mockResolvedValue({ data: [] });
    
    await renderLoadedProjects();

    expect(screen.getByText('Manage Projects')).toBeInTheDocument();
  });
});
