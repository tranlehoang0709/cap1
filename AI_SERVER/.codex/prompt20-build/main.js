"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
require("reflect-metadata");
const core_1 = require("@nestjs/core");
const config_1 = require("@nestjs/config");
const common_1 = require("@nestjs/common");
const swagger_1 = require("@nestjs/swagger");
const app_module_1 = require("./app.module");
const api_exception_filter_1 = require("./common/filters/api-exception.filter");
async function bootstrap() {
    const app = await core_1.NestFactory.create(app_module_1.AppModule);
    const config = app.get(config_1.ConfigService);
    app.enableCors({ origin: config.getOrThrow('app.corsOrigins'), credentials: true });
    app.useGlobalPipes(new common_1.ValidationPipe({
        whitelist: true,
        forbidNonWhitelisted: true,
        transform: true,
        transformOptions: { enableImplicitConversion: true },
    }));
    app.useGlobalFilters(new api_exception_filter_1.ApiExceptionFilter());
    app.enableShutdownHooks();
    const swaggerConfig = new swagger_1.DocumentBuilder()
        .setTitle('AIVA-IoT Backend API')
        .setDescription('REST API for the AIVA-IoT web application. Device wire protocol is documented separately and is not implemented here.')
        .setVersion('1.0.0')
        .addBearerAuth()
        .build();
    swagger_1.SwaggerModule.setup('api/docs', app, swagger_1.SwaggerModule.createDocument(app, swaggerConfig), { jsonDocumentUrl: 'api/docs-json' });
    await app.listen(config.getOrThrow('app.port'), process.env.HOST || '0.0.0.0');
}
void bootstrap();
//# sourceMappingURL=main.js.map