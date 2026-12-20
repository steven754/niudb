import { createApp } from "vue";
import {
  Button,
  Input,
  Drawer,
  Switch,
  Tag,
  Loading,
  MessagePlugin,
} from "tdesign-vue-next";
import "tdesign-vue-next/es/style/index.css";
import App from "./App.vue";
import "./style.css";
createApp(App)
  .use(Button)
  .use(Input)
  .use(Drawer)
  .use(Switch)
  .use(Tag)
  .use(Loading)
  .mount("#app");
