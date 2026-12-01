import React from 'react';
import { render, screen } from '@testing-library/react';
import StatewideReadinessSection from './StatewideReadinessSection';
import { getAggregateMetrics, getChargers } from '../api';

jest.mock('../api', () => ({
  getAggregateMetrics: jest.fn(),
  getChargers: jest.fn(),
}));

describe('StatewideReadinessSection', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    getAggregateMetrics.mockResolvedValue({
      data: {
        data: [
          {
            site_id: 1,
            site_peak_concurrent_kwh: 80,
            site_daily_max_kwh: 9,
            vehicle_count: 10,
          },
          {
            site_id: 2,
            site_peak_concurrent_kwh: null,
            site_daily_max_kwh: 500,
            vehicle_count: 4,
          },
          {
            site_id: 3,
            site_peak_concurrent_kwh: null,
            site_daily_max_kwh: null,
            vehicle_count: 0,
          },
        ],
      },
    });
    getChargers.mockResolvedValue({
      data: [
        { site_id: 1, kw: 7, port_count: 2, date_installed: '2025-01-01' },
        { site_id: 1, kw: 3, port_count: 2, date_installed: null },
        { site_id: 2, kw: 5, port_count: 2, date_installed: '2025-01-01' },
        { site_id: 3, kw: 5, port_count: 2, date_installed: '2025-01-01' },
      ],
    });
  });

  test('uses exact site peaks and excludes sites missing energy data from both totals', async () => {
    render(<StatewideReadinessSection hours={8} />);

    expect(await screen.findByText(/80\.0 kWh/)).toBeInTheDocument();
    expect(screen.getByText(/Fleet sites with energy data:/).parentElement).toHaveTextContent('1 / 2');
    expect(screen.getByText(/Fleet sites missing energy data:/).parentElement).toHaveTextContent('1');
    expect(screen.getByText(/Sites without fleet vehicles:/).parentElement).toHaveTextContent('1 (excluded)');
    expect(screen.getByText(/Vehicles Included:/).parentElement).toHaveTextContent('10');
    expect(screen.getByText(/Sites meeting installed demand:/).parentElement).toHaveTextContent('0 / 1 (0%)');
    expect(screen.getByText(/Installed:/).parentElement).toHaveTextContent('7.0 kW (70%)');
    expect(screen.getByText(/Total Known:/).parentElement).toHaveTextContent('10.0 kW (100%)');
  });
});
