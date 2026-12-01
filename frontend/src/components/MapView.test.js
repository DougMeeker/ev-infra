import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import MapView from './MapView';
import { getSite, getSiteMetrics, getServices, getChargers } from '../api';

jest.mock('../api', () => ({
  createSite: jest.fn(),
  getSite: jest.fn(() => Promise.resolve({ data: {
    id: 1,
    name: 'Test Site',
    address: '123 Main St',
    city: 'Sacramento',
    contact_name: 'Alex Smith',
    contact_phone: '555-0100',
  } })),
  getSiteMetrics: jest.fn(() => Promise.resolve({ data: {
    available_capacity_kw: 125,
    theoretical_capacity_kw: 200,
    last_year_peak_kw: 75,
    bill_count: 12,
    vehicle_count: 4,
    services: [{ utility: 'Test Utility', meter_number: 'M-1' }],
  } })),
  getServices: jest.fn(() => Promise.resolve({ data: [{
    id: 11,
    utility: 'Test Utility',
    meter_number: 'M-1',
    main_breaker_amps: 200,
    voltage: 480,
    phase_count: 3,
  }] })),
  getChargers: jest.fn(() => Promise.resolve({ data: [{ kw: 50 }] })),
}));

jest.mock('leaflet', () => ({
  Icon: {
    Default: {
      prototype: {},
      mergeOptions: jest.fn(),
    },
  },
  divIcon: jest.fn(() => ({})),
  DomUtil: { create: () => globalThis.document.createElement('div') },
  DomEvent: {
    disableClickPropagation: jest.fn(),
    disableScrollPropagation: jest.fn(),
  },
  Control: {
    extend: () => class {
      addTo() {}
    },
  },
}));

jest.mock('react-leaflet', () => {
  const React = require('react');
  const map = { flyTo: jest.fn(), removeControl: jest.fn() };
  return {
    MapContainer: ({ children }) => <div>{children}</div>,
    TileLayer: () => null,
    Marker: ({ children, eventHandlers }) => (
      <div>
        <button onClick={eventHandlers.popupopen}>Open marker</button>
        {children}
      </div>
    ),
    Popup: ({ children }) => <div>{children}</div>,
    useMapEvents: jest.fn(),
    useMap: () => map,
  };
});

test('shows service electrical details and other site data in the map popup', async () => {
  getSite.mockResolvedValue({ data: {
    id: 1,
    name: 'Test Site',
    address: '123 Main St',
    city: 'Sacramento',
    contact_name: 'Alex Smith',
    contact_phone: '555-0100',
  } });
  getSiteMetrics.mockResolvedValue({ data: {
    available_capacity_kw: 125,
    theoretical_capacity_kw: 200,
    last_year_peak_kw: 75,
    bill_count: 12,
    vehicle_count: 4,
  } });
  getServices.mockResolvedValue({ data: [{
    id: 11,
    utility: 'Test Utility',
    meter_number: 'M-1',
    main_breaker_amps: 200,
    voltage: 480,
    phase_count: 3,
  }] });
  getChargers.mockResolvedValue({ data: [{ kw: 50 }] });

  render(
    <MemoryRouter>
      <MapView sites={[{ id: 1, name: 'Test Site', latitude: 38, longitude: -121 }]} />
    </MemoryRouter>
  );

  fireEvent.click(screen.getByRole('button', { name: 'Open marker' }));

  expect(await screen.findByText(/200 A · 480 V · 3-phase/)).toBeInTheDocument();
  expect(screen.getByText('125')).toBeInTheDocument();
  expect(screen.getByText('1')).toBeInTheDocument();
  expect(screen.getByText('4')).toBeInTheDocument();
  expect(screen.getByText('Alex Smith (555-0100)')).toBeInTheDocument();
  expect(screen.getByText('123 Main St, Sacramento')).toBeInTheDocument();
});
