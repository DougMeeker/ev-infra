import React from 'react';
import { render, screen } from '@testing-library/react';
import { useParams } from 'react-router-dom';
import SiteDetails from '../pages/SiteDetails';
import { useAuth } from '../AuthProvider';
import {
  getSite,
  getSiteDepartments,
  getSiteScore,
  getSiteMetrics,
  getEquipmentEnergy,
  getVehicleCountsBySite,
} from '../api';

jest.mock('../AuthProvider', () => ({ useAuth: jest.fn() }));
jest.mock('../api', () => ({
  updateSite: jest.fn(),
  deleteSite: jest.fn(),
  getSiteMetrics: jest.fn(),
  getSite: jest.fn(),
  getEquipmentEnergy: jest.fn(),
  getVehicleCountsBySite: jest.fn(),
  getSiteDepartments: jest.fn(),
  getSiteScore: jest.fn(),
}));
jest.mock('../components/EquipmentSection', () => () => null);
jest.mock('../components/BillsSection', () => () => null);
jest.mock('../components/SiteProjectsSection', () => () => null);
jest.mock('../components/ChargersSection', () => () => null);
jest.mock('../components/FilesSection', () => () => null);
jest.mock('../components/ServicesSection', () => () => null);
jest.mock('../components/SiteCostsSection', () => () => null);
jest.mock('../components/ChargerCapacitySection', () => () => null);

describe('SiteDetails site deletion permissions', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    useParams.mockReturnValue({ id: '1' });
    getSite.mockResolvedValue({ data: { id: 1, name: 'Demo Site' } });
    getSiteDepartments.mockResolvedValue({ data: { items: [{ id: 1, district: 7 }] } });
    getSiteScore.mockResolvedValue({ data: null });
    getSiteMetrics.mockResolvedValue({ data: null });
    getEquipmentEnergy.mockResolvedValue({ data: null });
    getVehicleCountsBySite.mockResolvedValue({ data: {} });
  });

  const renderSite = async (role) => {
    useAuth.mockReturnValue({
      isAuthenticated: true,
      role,
      district: 7,
      siteId: null,
    });

    render(<SiteDetails />);

    await screen.findByRole('heading', { name: 'Demo Site' });
  };

  test('district users can edit matching sites but cannot see Delete Site', async () => {
    await renderSite('district');

    expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete Site' })).not.toBeInTheDocument();
  });

  test('Admin users can still see Delete Site', async () => {
    await renderSite('admin');

    expect(screen.getByRole('button', { name: 'Delete Site' })).toBeInTheDocument();
  });
});
