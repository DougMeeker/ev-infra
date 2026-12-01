/**
 * Tests for BillsSection component.
 */
import React from 'react';
import { render, screen, fireEvent, waitFor, act, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import BillsSection from './BillsSection';

// Mock the API module
jest.mock('../api', () => ({
  getBills: jest.fn(),
  getServices: jest.fn(),
  createBill: jest.fn(),
  updateBill: jest.fn(),
  deleteBill: jest.fn(),
}));

import { getBills, getServices, createBill, updateBill, deleteBill } from '../api';

const mockServices = [
  { id: 1, site_id: 1, utility: 'PG&E', meter_number: 'MTR-001' },
];

const mockBills = [
  { id: 1, service_id: 1, year: 2025, month: 1, energy_usage: 15000, max_power: 75.5 },
  { id: 2, service_id: 1, year: 2025, month: 2, energy_usage: 16000, max_power: 80 },
];

describe('BillsSection', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    getBills.mockResolvedValue({ data: mockBills });
    getServices.mockResolvedValue({ data: mockServices });
  });

  const renderBillsSection = async (props = {}) => {
    const result = render(<BillsSection siteId={1} {...props} />);
    const responses = [
      ...getBills.mock.results,
      ...getServices.mock.results,
    ].map(({ value }) => value);

    await act(async () => {
      await Promise.all(responses);
    });

    return result;
  };

  test('renders loading state initially', async () => {
    let resolveBills;
    let resolveServices;
    getBills.mockReturnValue(new Promise(resolve => {
      resolveBills = resolve;
    }));
    getServices.mockReturnValue(new Promise(resolve => {
      resolveServices = resolve;
    }));

    const { container } = render(<BillsSection siteId={1} />);
    await waitFor(() => {
      expect(container.querySelector('.sk-table-row')).toBeInTheDocument();
    });

    await act(async () => {
      resolveBills({ data: mockBills });
      resolveServices({ data: mockServices });
    });
    await screen.findByText('2025-01');
  });

  test('renders bills after loading', async () => {
    await renderBillsSection();

    expect(screen.getByText('2025-01')).toBeInTheDocument();
    expect(screen.getByText('2025-02')).toBeInTheDocument();
  });

  test('renders add bill form when services exist', async () => {
    await renderBillsSection({ canEdit: true });

    expect(screen.getByPlaceholderText('Year')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Month')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Energy kWh')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Max kW')).toBeInTheDocument();
  });

  test('shows warning when no services exist', async () => {
    getServices.mockResolvedValue({ data: [] });

    await renderBillsSection();

    expect(screen.getByText(/You need to add at least one service/i)).toBeInTheDocument();
  });

  test('displays energy usage in table', async () => {
    await renderBillsSection();

    const januaryBill = screen.getByRole('row', { name: /2025-01/ });
    expect(within(januaryBill).getByText('15,000')).toBeInTheDocument();
    const februaryBill = screen.getByRole('row', { name: /2025-02/ });
    expect(within(februaryBill).getByText('16,000')).toBeInTheDocument();
  });

  test('displays max power in table', async () => {
    await renderBillsSection();

    const januaryBill = screen.getByRole('row', { name: /2025-01/ });
    expect(within(januaryBill).getByText('75.5')).toBeInTheDocument();
    const februaryBill = screen.getByRole('row', { name: /2025-02/ });
    expect(within(februaryBill).getByText('80')).toBeInTheDocument();
  });

  test('renders edit button for each bill', async () => {
    await renderBillsSection({ canEdit: true });

    expect(screen.getAllByText('Edit')).toHaveLength(2);
  });

  test('renders delete button for each bill', async () => {
    await renderBillsSection({ canEdit: true });

    expect(screen.getAllByText('Delete')).toHaveLength(2);
  });

  test('shows no bills message when empty', async () => {
    getBills.mockResolvedValue({ data: [] });

    await renderBillsSection();

    expect(screen.getByText(/No bills yet/i)).toBeInTheDocument();
  });

  test('calls onTotalsChange with total energy', async () => {
    const mockOnTotalsChange = jest.fn();

    await renderBillsSection({ onTotalsChange: mockOnTotalsChange });

    expect(mockOnTotalsChange).toHaveBeenCalledWith(31000); // 15000 + 16000
  });
});
