const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
const options = config.transformer.getTransformOptions;

config.transformer.getTransformOptions = async (...args) => {
  const found = await options?.(...args);
  return { ...found, transform: { ...found?.transform, inlineRequires: args[1].platform !== "web" } };
};

module.exports = config;
