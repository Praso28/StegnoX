import api from './api';

const message = (error, fallback) => error.response?.data?.message || fallback;

export const getOperations = async () => {
  const response = await api.get('/ctf/operations');
  return response.data.data;
};

export const runMagic = async (input, flagFormat) => {
  try {
    const response = await api.post('/ctf/magic', { input, flag_format: flagFormat || undefined });
    return response.data.data;
  } catch (error) {
    throw new Error(message(error, 'Decoding failed.'));
  }
};

export const runDecoder = async (input, decoder, flagFormat) => {
  try {
    const response = await api.post('/ctf/decode', { input, decoder, flag_format: flagFormat || undefined });
    return response.data.data;
  } catch (error) {
    throw new Error(message(error, 'Decoding failed.'));
  }
};

export const runCipher = async (payload) => {
  try {
    const response = await api.post('/ctf/cipher', payload);
    return response.data.data;
  } catch (error) {
    throw new Error(message(error, 'Operation failed.'));
  }
};

const upload = (file, fields = {}) => {
  const form = new FormData();
  form.append('file', file);
  Object.entries(fields).forEach(([k, v]) => v !== undefined && v !== '' && form.append(k, v));
  return form;
};

export const stegoScan = async (file, flagFormat) => {
  try {
    const response = await api.post('/ctf/stego-scan', upload(file, { flag_format: flagFormat }));
    return response.data.data;
  } catch (error) {
    throw new Error(message(error, 'Image scan failed.'));
  }
};

export const bitPlane = async (file, channel, bit) => {
  try {
    const response = await api.post('/ctf/bit-plane', upload(file, { channel, bit }), { responseType: 'blob' });
    return response.data;
  } catch (error) {
    throw new Error('Could not render the bit plane.');
  }
};

export const fixPng = async (file, width, height) => {
  try {
    const response = await api.post('/ctf/fix-png', upload(file, { width, height }), { responseType: 'blob' });
    return response.data;
  } catch (error) {
    throw new Error('Could not fix the PNG.');
  }
};
