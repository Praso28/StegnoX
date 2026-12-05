import api from './api';

/**
 * Analyze an image for steganography
 * @param {File} file - Image file
 * @param {string} methods - Comma-separated list of methods or 'all'
 * @returns {Promise<Object>} - Analysis results
 */
export const analyzeImage = async (file, methods = 'all') => {
  try {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('methods', methods);
    
    const response = await api.post('/analysis/analyze', formData);
    
    return response.data.data;
  } catch (error) {
    throw new Error(
      error.response?.data?.message || 
      'Failed to analyze image. Please try again.'
    );
  }
};

/**
 * Encode a message in an image
 * @param {File} file - Image file
 * @param {string} message - Message to encode
 * @param {string} method - Encoding method
 * @returns {Promise<Object>} - Encoding results
 */
export const encodeMessage = async (file, message, method = 'lsb_encoding') => {
  try {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('message', message);
    formData.append('method', method);
    
    const response = await api.post('/analysis/encode', formData);
    
    return response.data.data;
  } catch (error) {
    throw new Error(
      error.response?.data?.message || 
      'Failed to encode message. Please try again.'
    );
  }
};

/**
 * Download an encoded image (requires the auth header, so it is fetched as a blob)
 * @param {string} filename - Image filename returned by encodeMessage
 * @returns {Promise<Blob>} - Image data
 */
export const downloadImage = async (filename) => {
  try {
    const response = await api.get(`/analysis/images/${encodeURIComponent(filename)}`, {
      responseType: 'blob'
    });
    return response.data;
  } catch (error) {
    throw new Error('Failed to download the encoded image.');
  }
};
